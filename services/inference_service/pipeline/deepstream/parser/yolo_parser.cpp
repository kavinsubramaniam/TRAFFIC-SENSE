/**
 * MODULE: yolo_parser.cpp
 *
 * Purpose:
 *     YOLOv8 output parsers for nvinferserver (DeepStream custom parse
 *     library). DeepStream calls these functions directly on every inference
 *     result, so parsing runs in native code with no Python per frame. They
 *     are compiled into libnvds_yolo_parser.so (see the Makefile) and named in
 *     the custom_parse_*_func settings of the PGIE and SGIE configs.
 *
 *     Both Triton models export the standard YOLOv8 head: one tensor
 *     "output0" shaped [1, 4 + num_classes, 8400]. Each of the 8400 columns is
 *     one anchor: rows 0-3 are the box (center x, center y, width, height) in
 *     network pixels (640x640), and the remaining rows are per-class scores.
 *
 * Responsibilities:
 *     - Turn the two-wheeler detector's output into candidate boxes;
 *       nvinferserver then runs NMS and scales them to the frame
 *       (NvDsInferParseYoloV8).
 *     - Reduce the helmet model's detections in each two-wheeler crop to one
 *       label: "no_helmet" if any rider has no helmet, else "helmet"
 *       (NvDsInferClassifyHelmet).
 */

#include <cstring>
#include <string>
#include <vector>

#include "nvdsinfer_custom_impl.h"

namespace {

/**
 * Purpose:
 *     A view of one YOLOv8 output tensor that hides its memory layout.
 *     Exports can be [channels, anchors] or [anchors, channels]; at() reads a
 *     value the same way for both.
 *
 * Attributes:
 *     data:
 *         Pointer to the tensor's floats (owned by nvinferserver).
 *     channels:
 *         4 box values + number of classes.
 *     anchors:
 *         Number of anchors (8400 for a 640x640 input).
 *     transposed:
 *         True if the tensor is laid out [anchors, channels].
 *
 * Main operations:
 *     - at(): read the value for one channel and anchor.
 *
 * Lifecycle:
 *     Created on the stack by each parse function, filled by readOutput(),
 *     and gone when the function returns. It only points at the tensor and
 *     never frees it.
 */
struct YoloOutput {
    const float *data = nullptr;
    unsigned int channels = 0;  // 4 + num_classes
    unsigned int anchors = 0;   // 8400 for a 640x640 input
    bool transposed = false;    // true if laid out [anchors, channels]

    /**
     * Purpose:
     *     Read one value from the tensor.
     *
     * Inputs:
     *     channel:
     *         Row: 0-3 box, 4+ class scores.
     *     anchor:
     *         Column: 0 to anchors-1.
     *
     * Process:
     *     1. Compute the flat index for the tensor's layout.
     *     2. Return the float at that index.
     *
     * Output:
     *     The value at (channel, anchor).
     */
    float at(unsigned int channel, unsigned int anchor) const {
        return transposed ? data[anchor * channels + channel]
                          : data[channel * anchors + anchor];
    }
};

/**
 * Purpose:
 *     Wrap the first output layer in a YoloOutput.
 *
 * Inputs:
 *     layers:
 *         Output layers from nvinferserver (only the first is used).
 *     out:
 *         Filled in on success.
 *
 * Process:
 *     1. Fail if there is no layer, no buffer or fewer than 2 dimensions.
 *     2. Read the last two dimensions; the batch dimension, if present, is
 *        ignored because one frame or crop is processed at a time.
 *     3. Treat the longer axis as anchors to decide the layout.
 *
 * Output:
 *     false when the tensor is missing or too small to be YOLOv8; true
 *     otherwise.
 */
bool readOutput(const std::vector<NvDsInferLayerInfo> &layers, YoloOutput &out) {
    if (layers.empty() || layers[0].buffer == nullptr) {
        return false;
    }
    const NvDsInferDims &dims = layers[0].inferDims;
    if (dims.numDims < 2) {
        return false;
    }
    unsigned int a = dims.d[dims.numDims - 2];
    unsigned int b = dims.d[dims.numDims - 1];

    out.data = static_cast<const float *>(layers[0].buffer);
    // The anchor axis is always the long one (8400 vs 5 or 6).
    out.transposed = a > b;
    out.channels = out.transposed ? b : a;
    out.anchors = out.transposed ? a : b;
    return out.channels > 4;
}

/**
 * Purpose:
 *     Clamp a value to a range.
 *
 * Inputs:
 *     v:
 *         The value.
 *     lo:
 *         Lower bound.
 *     hi:
 *         Upper bound.
 *
 * Process:
 *     1. Return lo if v is below it, hi if above, otherwise v.
 *
 * Output:
 *     v limited to [lo, hi].
 */
float clampf(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

// Class order of the helmet model (must match its labels file).
const char *kHelmetLabels[] = {"helmet", "no_helmet"};

}  // namespace

/**
 * Purpose:
 *     Turn the two-wheeler detector's output into candidate boxes.
 *
 * Inputs:
 *     outputLayersInfo:
 *         The model's output tensors.
 *     networkInfo:
 *         Network input size (640x640); boxes are clamped to it.
 *     detectionParams:
 *         Per-class confidence thresholds from the config.
 *     objectList:
 *         Receives one entry per box above its threshold.
 *
 * Process:
 *     1. Read the output tensor (fail if it is not YOLOv8).
 *     2. For each anchor, pick the best class and its score.
 *     3. Skip it if the score is below that class's threshold (0.25 if the
 *        config lists fewer classes).
 *     4. Convert center/size to corners, clamp to the network input, and
 *        drop boxes under 1 pixel.
 *     5. Add the box to objectList; nvinferserver then runs NMS.
 *
 * Output:
 *     false when the output can't be read (DeepStream logs an error); true
 *     otherwise.
 *
 * Why:
 *     extern "C" so DeepStream can find the function by name in the library.
 */
extern "C" bool NvDsInferParseYoloV8(
    std::vector<NvDsInferLayerInfo> const &outputLayersInfo,
    NvDsInferNetworkInfo const &networkInfo,
    NvDsInferParseDetectionParams const &detectionParams,
    std::vector<NvDsInferObjectDetectionInfo> &objectList) {
    YoloOutput out;
    if (!readOutput(outputLayersInfo, out)) {
        return false;
    }
    const unsigned int numClasses = out.channels - 4;
    const float netW = static_cast<float>(networkInfo.width);
    const float netH = static_cast<float>(networkInfo.height);

    for (unsigned int i = 0; i < out.anchors; ++i) {
        // Pick the best class for this anchor.
        unsigned int bestClass = 0;
        float bestScore = out.at(4, i);
        for (unsigned int c = 1; c < numClasses; ++c) {
            float score = out.at(4 + c, i);
            if (score > bestScore) {
                bestScore = score;
                bestClass = c;
            }
        }

        // The config's per-class threshold, or 0.25 if it lists fewer classes.
        float threshold = bestClass < detectionParams.perClassPreclusterThreshold.size()
                              ? detectionParams.perClassPreclusterThreshold[bestClass]
                              : 0.25f;
        if (bestScore < threshold) {
            continue;
        }

        // Center/size -> corners, clamped to the network input; tiny boxes are dropped.
        float cx = out.at(0, i), cy = out.at(1, i);
        float w = out.at(2, i), h = out.at(3, i);
        float left = clampf(cx - w / 2, 0, netW);
        float top = clampf(cy - h / 2, 0, netH);
        float right = clampf(cx + w / 2, 0, netW);
        float bottom = clampf(cy + h / 2, 0, netH);
        if (right - left < 1 || bottom - top < 1) {
            continue;
        }

        NvDsInferObjectDetectionInfo obj{};
        obj.classId = bestClass;
        obj.detectionConfidence = bestScore;
        obj.left = left;
        obj.top = top;
        obj.width = right - left;
        obj.height = bottom - top;
        objectList.push_back(obj);
    }
    return true;
}

/**
 * Purpose:
 *     Reduce the helmet model's detections in one vehicle crop to one label.
 *
 * Inputs:
 *     outputLayersInfo:
 *         The model's output tensors (must have 6 channels: 4 box values +
 *         helmet + no_helmet).
 *     networkInfo:
 *         Unused.
 *     classifierThreshold:
 *         Minimum score for a label (from the config).
 *     attrList:
 *         Receives the label, if any.
 *     descString:
 *         Receives the label text.
 *
 * Process:
 *     1. Read the output tensor (fail unless it has 6 channels).
 *     2. Find the best helmet and no_helmet score over every anchor.
 *     3. Choose no_helmet if it reaches the threshold, else helmet if it
 *        does, else no label.
 *     4. Add the label as an attribute; DeepStream frees its text.
 *
 * Output:
 *     false when the output can't be read; true otherwise, including when no
 *     class is confident enough (the crop then gets no label).
 *
 * Why:
 *     The helmet model is a detector, but the SGIE needs a classifier
 *     result: one label per crop.
 */
extern "C" bool NvDsInferClassifyHelmet(
    std::vector<NvDsInferLayerInfo> const &outputLayersInfo,
    NvDsInferNetworkInfo const & /*networkInfo*/,
    float classifierThreshold,
    std::vector<NvDsInferAttribute> &attrList,
    std::string &descString) {
    YoloOutput out;
    if (!readOutput(outputLayersInfo, out) || out.channels != 6) {
        return false;
    }

    // Best score for each class over every anchor in the crop.
    float best[2] = {0.0f, 0.0f};
    for (unsigned int i = 0; i < out.anchors; ++i) {
        for (unsigned int c = 0; c < 2; ++c) {
            float score = out.at(4 + c, i);
            if (score > best[c]) {
                best[c] = score;
            }
        }
    }

    // A rider without a helmet is the violation, so it wins over a helmet
    // seen on another rider in the same crop.
    int label = -1;
    if (best[1] >= classifierThreshold) {
        label = 1;
    } else if (best[0] >= classifierThreshold) {
        label = 0;
    }
    if (label < 0) {
        return true;  // Not confident either way: no label for this crop.
    }

    NvDsInferAttribute attr{};
    attr.attributeIndex = 0;
    attr.attributeValue = static_cast<unsigned int>(label);
    attr.attributeConfidence = best[label];
    attr.attributeLabel = strdup(kHelmetLabels[label]);  // freed by DeepStream
    attrList.push_back(attr);
    descString.append(kHelmetLabels[label]);
    return true;
}

// Compile-time checks that the signatures match what DeepStream expects.
CHECK_CUSTOM_PARSE_FUNC_PROTOTYPE(NvDsInferParseYoloV8);
CHECK_CUSTOM_CLASSIFIER_PARSE_FUNC_PROTOTYPE(NvDsInferClassifyHelmet);
