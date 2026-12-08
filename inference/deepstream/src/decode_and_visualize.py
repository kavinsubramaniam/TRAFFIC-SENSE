
import numpy as np

from pyservicemaker import (
    Pipeline,
    Probe,
    BatchMetadataOperator,
    osd,
)


# ============================================================
# MODEL CONFIGURATION
# ============================================================

MODEL_WIDTH = 640
MODEL_HEIGHT = 640

CONFIDENCE_THRESHOLD = 0.25
NMS_IOU_THRESHOLD = 0.45

MAX_DETECTIONS = 100

PIPELINE_WIDTH = 1280
PIPELINE_HEIGHT = 720


# ============================================================
# YOLO OUTPUT DECODER
# ============================================================

class YOLODecoder:

    def __init__(self):

        self.scale = min(
            MODEL_WIDTH / PIPELINE_WIDTH,
            MODEL_HEIGHT / PIPELINE_HEIGHT
        )

        self.resized_width = int(PIPELINE_WIDTH * self.scale)
        self.resized_height = int(PIPELINE_HEIGHT * self.scale)

        self.pad_x = (MODEL_WIDTH - self.resized_width) / 2
        self.pad_y = (MODEL_HEIGHT - self.resized_height) / 2

        print("\nYOLO Decoder Configuration")
        print("Scale:", self.scale)
        print(
            "Resized dimensions:",
            self.resized_width,
            self.resized_height
        )
        print("Padding:", self.pad_x, self.pad_y)

    def decode(self, output):

        if output.shape != (5, 8400):
            raise ValueError(
                f"Unexpected YOLO output shape: {output.shape}"
            )

        # Extract predictions.
        cx = output[0]
        cy = output[1]
        width = output[2]
        height = output[3]
        confidence = output[4]

        # Confidence filtering.
        mask = confidence >= CONFIDENCE_THRESHOLD

        if not np.any(mask):
            return []

        cx = cx[mask]
        cy = cy[mask]
        width = width[mask]
        height = height[mask]
        confidence = confidence[mask]

        # Convert center coordinates into corner coordinates.
        x1 = cx - width / 2
        y1 = cy - height / 2
        x2 = cx + width / 2
        y2 = cy + height / 2

        boxes = np.stack(
            [x1, y1, x2, y2],
            axis=1
        )

        # Reverse letterbox transformation.
        boxes[:, [0, 2]] = (
            boxes[:, [0, 2]] - self.pad_x
        ) / self.scale

        boxes[:, [1, 3]] = (
            boxes[:, [1, 3]] - self.pad_y
        ) / self.scale

        # Clip boxes to Streammux dimensions.
        boxes[:, [0, 2]] = np.clip(
            boxes[:, [0, 2]],
            0,
            PIPELINE_WIDTH
        )

        boxes[:, [1, 3]] = np.clip(
            boxes[:, [1, 3]],
            0,
            PIPELINE_HEIGHT
        )

        # Remove invalid boxes.
        valid = (
            (boxes[:, 2] > boxes[:, 0]) &
            (boxes[:, 3] > boxes[:, 1])
        )

        boxes = boxes[valid]
        confidence = confidence[valid]

        if len(boxes) == 0:
            return []

        # Apply NMS.
        keep = self.nms(
            boxes,
            confidence,
            NMS_IOU_THRESHOLD
        )

        detections = []

        for index in keep[:MAX_DETECTIONS]:

            detections.append({
                "class_id": 0,
                "confidence": float(confidence[index]),
                "x1": float(boxes[index, 0]),
                "y1": float(boxes[index, 1]),
                "x2": float(boxes[index, 2]),
                "y2": float(boxes[index, 3]),
            })

        return detections

    @staticmethod
    def nms(boxes, scores, iou_threshold):

        x1 = boxes[:, 0]
        y1 = boxes[:, 1]
        x2 = boxes[:, 2]
        y2 = boxes[:, 3]

        areas = (
            (x2 - x1) *
            (y2 - y1)
        )

        order = np.argsort(scores)[::-1]

        keep = []

        while order.size > 0:

            current = order[0]
            keep.append(current)

            if len(keep) >= MAX_DETECTIONS:
                break

            remaining = order[1:]

            if remaining.size == 0:
                break

            xx1 = np.maximum(
                x1[current],
                x1[remaining]
            )

            yy1 = np.maximum(
                y1[current],
                y1[remaining]
            )

            xx2 = np.minimum(
                x2[current],
                x2[remaining]
            )

            yy2 = np.minimum(
                y2[current],
                y2[remaining]
            )

            intersection_width = np.maximum(
                0,
                xx2 - xx1
            )

            intersection_height = np.maximum(
                0,
                yy2 - yy1
            )

            intersection = (
                intersection_width *
                intersection_height
            )

            union = (
                areas[current] +
                areas[remaining] -
                intersection
            )

            iou = intersection / (union + 1e-6)

            order = remaining[iou <= iou_threshold]

        return keep


# ============================================================
# DETECTION PROBE
# ============================================================

class TrafficDetectionProbe(BatchMetadataOperator):

    def __init__(self):

        super().__init__()

        self.decoder = YOLODecoder()

        self.frames_seen = 0
        self.total_detections = 0

        # Inspect metadata only once.
        self.metadata_inspected = False


    def inspect_object_metadata(self, object_meta):
        print("\n========== OBJECT METADATA INSPECTION ==========")

        print("\nObjectMetadata fields:")
        print([
            name for name in dir(object_meta)
            if not name.startswith("_")
        ])

        print("\nRectParams fields:")
        print([
            name for name in dir(object_meta.rect_params)
            if not name.startswith("_")
        ])

        # Inspect nv_bbox_info.
        if hasattr(object_meta, "nv_bbox_info"):

            bbox_info = object_meta.nv_bbox_info

            print("\nnv_bbox_info type:")
            print(type(bbox_info))

            print("\nnv_bbox_info fields:")
            print([
                name for name in dir(bbox_info)
                if not name.startswith("_")
            ])

            # Inspect nested fields if available.
            for field in dir(bbox_info):

                if field.startswith("_"):
                    continue

                try:
                    value = getattr(bbox_info, field)

                    print(f"\nnv_bbox_info.{field}:")
                    print("Type:", type(value))

                    if not isinstance(
                        value,
                        (int, float, str, bool, type(None))
                    ):
                        print([
                            name for name in dir(value)
                            if not name.startswith("_")
                        ])

                except Exception as exc:
                    print(f"Could not inspect {field}: {exc}")

        else:
            print("\nnv_bbox_info is NOT exposed.")

        print("================================================\n")


    def handle_metadata(self, batch_meta):

        for frame_meta in batch_meta.frame_items:

            for user_meta in frame_meta.tensor_items:

                tensor_output = user_meta.as_tensor_output()

                output_layers = tensor_output.get_layers()

                if "output0" not in output_layers:
                    continue

                output = np.from_dlpack(
                    output_layers["output0"]
                )

                detections = self.decoder.decode(output)

                self.frames_seen += 1
                self.total_detections += len(detections)

                # Convert detections into DeepStream object metadata.
                for detection in detections:

                    object_meta = batch_meta.acquire_object_meta()

                    # Inspect the first created object only.
                    if not self.metadata_inspected:

                        self.metadata_inspected = True

                        self.inspect_object_metadata(object_meta)

                    object_meta.class_id = 0
                    object_meta.label = "Two-wheeler"
                    object_meta.confidence = detection["confidence"]

                    # Identify this metadata as coming from our primary detector.
                    object_meta.unique_component_id = 1

                    # Tell DeepStream this detection has not been tracked yet.
                    object_meta.object_id = 0xFFFFFFFFFFFFFFFF

                    rect = object_meta.rect_params

                    rect.left = detection["x1"]
                    rect.top = detection["y1"]

                    rect.width = (
                        detection["x2"] - detection["x1"]
                    )

                    rect.height = (
                        detection["y2"] - detection["y1"]
                    )

                    rect.border_width = 3

                    rect.border_color = osd.Color(
                        0.0, 1.0, 0.0, 1.0
                    )

                    frame_meta.append(object_meta)

                if self.frames_seen == 1:
                    print("\n========== PRE-TRACKER INSPECTION ==========")
                    print("Frame number:", frame_meta.frame_number)

                    object_count = 0

                    for obj in frame_meta.object_items:






                        object_count += 1

                        print(f"\nObject {object_count}")

                        print("Class ID:", obj.class_id)
                        print("Confidence:", obj.confidence)
                        print("Object ID:", obj.object_id)
                        print("Component ID:", obj.unique_component_id)

                        rect = obj.rect_params

                        print("Bounding box:")
                        print("  Left:", rect.left)
                        print("  Top:", rect.top)
                        print("  Width:", rect.width)
                        print("  Height:", rect.height)

                    print("\nTotal objects attached:", object_count)
                    print("============================================\n")

            if self.frames_seen > 0 and self.frames_seen % 100 == 0:

                print(
                    f"Frames: {self.frames_seen} | "
                    f"Total detections: {self.total_detections}",
                    flush=True
                )

    def print_summary(self):

        print("\n========== DETECTION SUMMARY ==========")

        print("Frames processed:", self.frames_seen)

        print("Total detections:", self.total_detections)

        if self.frames_seen:
            print(
                "Average detections per frame:",
                round(
                    self.total_detections / self.frames_seen,
                    2
                )
            )

        print("=======================================")


# ============================================================
# TRACKING METADATA PROBE
# ============================================================

class TrackingMetadataProbe(BatchMetadataOperator):

    def __init__(self):

        super().__init__()

        self.frames_processed = 0
        self.total_objects = 0
        self.unique_track_ids = set()
        self.untracked_objects = 0
        self.text_params_inspected = False

    def handle_metadata(self, batch_meta):

        for frame_meta in batch_meta.frame_items:

            self.frames_processed += 1

            frame_objects = 0

            for obj in frame_meta.object_items:

                frame_objects += 1
                self.total_objects += 1

                # Inspect text parameters only once.
                if not self.text_params_inspected:

                    self.text_params_inspected = True

                    print("\n========== TEXT PARAMS INSPECTION ==========")
                    print("Text params type:", type(obj.text_params))
                    print("Text params fields:")
                    print([
                        name for name in dir(obj.text_params)
                        if not name.startswith("_")
                    ])
                    print("============================================\n")

                track_id = int(obj.object_id)

                # Explicitly construct the OSD display label.
                if track_id != 0xFFFFFFFFFFFFFFFF:

                    text = obj.text_params

                    text.display_text = (
                        f"Two-wheeler | ID: {track_id} | "
                        f"Conf: {obj.confidence:.2f}"
                    )

                    text.x_offset = int(obj.rect_params.left)
                    text.y_offset = max(
                        0,
                        int(obj.rect_params.top) - 25
                    )

                if not self.text_params_inspected:

                    self.text_params_inspected = True

                    text = obj.text_params

                    print("\n========== TEXT PARAMS DETAILS ==========")

                    print("Font params type:", type(text.font_params))
                    print("Font params fields:")
                    print([
                        name for name in dir(text.font_params)
                        if not name.startswith("_")
                    ])

                    print("\nBackground color type:", type(text.text_bg_clr))
                    print("Background color fields:")
                    print([
                        name for name in dir(text.text_bg_clr)
                        if not name.startswith("_")
                    ])

                    print("=========================================\n")



                # UINT64_MAX represents an untracked object.
                if track_id == 0xFFFFFFFFFFFFFFFF:

                    self.untracked_objects += 1
                    continue

                self.unique_track_ids.add(track_id)

                if self.frames_processed <= 20:

                    print(
                        f"Frame: {frame_meta.frame_number}"
                        f" | Track ID: {track_id}"
                        f" | Class: {obj.class_id}"
                        f" | Tracker confidence: {obj.tracker_confidence:.3f}"
                        f" | Detection confidence: {obj.confidence:.3f}"
                        f" | Box: "
                        f"({obj.rect_params.left:.1f}, "
                        f"{obj.rect_params.top:.1f}, "
                        f"{obj.rect_params.width:.1f}, "
                        f"{obj.rect_params.height:.1f})",
                        flush=True
                    )

            if self.frames_processed % 100 == 0:

                print(
                    f"[TRACKING] Frames: {self.frames_processed}"
                    f" | Objects: {self.total_objects}"
                    f" | Unique IDs: {len(self.unique_track_ids)}"
                    f" | Untracked: {self.untracked_objects}",
                    flush=True
                )

    def print_summary(self):

        print("\n========== TRACKING SUMMARY ==========")

        print("Frames processed:", self.frames_processed)

        print("Total tracked objects observed:", self.total_objects)

        print("Unique tracking IDs:", len(self.unique_track_ids))

        print("Untracked objects:", self.untracked_objects)

        print("======================================")


# ============================================================
# MAIN
# ============================================================

def main():

    config_path = (
        "/workspace/TRAFFIC-SENSE/"
        "inference/deepstream/configs/"
        "traffic_sense_visualize.yaml"
    )

    pipeline = Pipeline(
        "trafficsense_visualizer",
        config_path
    )

    detection_probe = TrafficDetectionProbe()
    tracking_probe = TrackingMetadataProbe()

    detection_probe_handle = Probe(
        "traffic_detection_probe",
        detection_probe
    )

    tracking_probe_handle = Probe(
        "tracking_metadata",
        tracking_probe
    )

    # Attach probes before starting the pipeline.
    pipeline.attach("infer", detection_probe_handle)
    pipeline.attach("tracker", tracking_probe_handle)

    pipeline.start().wait()

    detection_probe.print_summary()
    tracking_probe.print_summary()


if __name__ == "__main__":
    main()
