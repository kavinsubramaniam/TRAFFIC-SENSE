
#include <gst/gst.h>
#include <gst/base/gstbasetransform.h>

#include "gstnvdsmeta.h"

#define PACKAGE "trafficsense"

typedef struct _GstTSInferFlag {
    GstBaseTransform parent;

    guint64 processed_buffers;
    guint64 processed_frames;
} GstTSInferFlag;

typedef struct _GstTSInferFlagClass {
    GstBaseTransformClass parent_class;
} GstTSInferFlagClass;


G_DEFINE_TYPE(
    GstTSInferFlag,
    gst_ts_infer_flag,
    GST_TYPE_BASE_TRANSFORM
)


static GstFlowReturn
gst_ts_infer_flag_transform_ip(
    GstBaseTransform *base,
    GstBuffer *buffer
) {
    GstTSInferFlag *self =
        reinterpret_cast<GstTSInferFlag *>(base);

    NvDsBatchMeta *batch_meta =
        gst_buffer_get_nvds_batch_meta(buffer);

    if (batch_meta == nullptr) {

        GST_WARNING_OBJECT(
            self,
            "No NvDsBatchMeta found on buffer"
        );

        return GST_FLOW_OK;
    }

    guint frames_in_batch = 0;

    for (
        NvDsMetaList *frame_node = batch_meta->frame_meta_list;
        frame_node != nullptr;
        frame_node = frame_node->next
    ) {

        NvDsFrameMeta *frame_meta =
            static_cast<NvDsFrameMeta *>(frame_node->data);

        if (frame_meta == nullptr) {
            continue;
        }

        // Mark inference as completed for this frame.
        frame_meta->bInferDone = TRUE;

        frames_in_batch++;

        self->processed_frames++;
    }

    self->processed_buffers++;

    // Print diagnostics periodically.
    if (self->processed_buffers == 1 ||
        self->processed_buffers % 100 == 0) {

        GST_INFO_OBJECT(
            self,
            "Buffer: %" G_GUINT64_FORMAT
            " | Frames in batch: %u"
            " | Total frames: %" G_GUINT64_FORMAT,
            self->processed_buffers,
            frames_in_batch,
            self->processed_frames
        );

        // Verify the flag after setting it.
        for (
            NvDsMetaList *frame_node = batch_meta->frame_meta_list;
            frame_node != nullptr;
            frame_node = frame_node->next
        ) {

            NvDsFrameMeta *frame_meta =
                static_cast<NvDsFrameMeta *>(frame_node->data);

            if (frame_meta != nullptr) {

                GST_INFO_OBJECT(
                    self,
                    "Frame %d | bInferDone = %s | Objects = %u",
                    frame_meta->frame_num,
                    frame_meta->bInferDone ? "TRUE" : "FALSE",
                    frame_meta->num_obj_meta
                );
            }
        }
    }

    return GST_FLOW_OK;
}


static void
gst_ts_infer_flag_class_init(
    GstTSInferFlagClass *klass
) {

    GstElementClass *element_class =
        GST_ELEMENT_CLASS(klass);

    GstBaseTransformClass *transform_class =
        GST_BASE_TRANSFORM_CLASS(klass);

    transform_class->transform_ip =
        gst_ts_infer_flag_transform_ip;

    gst_element_class_set_static_metadata(
        element_class,
        "TrafficSense Inference Flag Bridge",
        "Filter/Metadata",
        "Sets DeepStream frame inference completion metadata",
        "TrafficSense"
    );

    GstCaps *caps = gst_caps_new_any();

    GstPadTemplate *sink_template =
        gst_pad_template_new(
            "sink",
            GST_PAD_SINK,
            GST_PAD_ALWAYS,
            caps
        );

    GstPadTemplate *src_template =
        gst_pad_template_new(
            "src",
            GST_PAD_SRC,
            GST_PAD_ALWAYS,
            caps
        );

    gst_element_class_add_pad_template(
        element_class,
        sink_template
    );

    gst_element_class_add_pad_template(
        element_class,
        src_template
    );

    gst_caps_unref(caps);
}


static void
gst_ts_infer_flag_init(
    GstTSInferFlag *self
) {

    self->processed_buffers = 0;
    self->processed_frames = 0;

    // Process buffers in-place without copying video data.
    gst_base_transform_set_in_place(
        GST_BASE_TRANSFORM(self),
        TRUE
    );

    gst_base_transform_set_passthrough(
        GST_BASE_TRANSFORM(self),
        FALSE
    );
}


static gboolean
plugin_init(GstPlugin *plugin)
{
    return gst_element_register(
        plugin,
        "tsinferflag",
        GST_RANK_NONE,
        gst_ts_infer_flag_get_type()
    );
}


GST_PLUGIN_DEFINE(
    GST_VERSION_MAJOR,
    GST_VERSION_MINOR,
    tsinferflag,
    "TrafficSense DeepStream metadata bridge",
    plugin_init,
    "1.0.0",
    "Proprietary",
    "TrafficSense",
    "https://example.com"
)
