from pyservicemaker import BatchMetadataOperator, probe


@probe(name="inference_debug")
class InferenceDebug(BatchMetadataOperator):

    def handle_metadata(self, batch_meta):

        print("\n========== DEEPSTREAM INFERENCE DEBUG ==========")

        print("Number of frames:", batch_meta.n_frames)

        # PATH A: Parsed detection metadata
        try:
            detections = batch_meta.extract(batch_meta.n_frames)

            print("\n--- PARSED DETECTIONS ---")

            for frame_index, detection in enumerate(detections):
                if detection is not None:
                    print(f"Frame {frame_index}: {detection}")

        except Exception as exc:
            print("Detection extraction failed:", exc)

        # PATH B: Raw inference tensors
        print("\n--- RAW INFERENCE TENSORS ---")

        for frame in batch_meta.frame_items:

            print(
                f"\nFrame number: {frame.frame_number}, "
                f"Source ID: {frame.source_id}"
            )

            for user_meta in frame.tensor_items:

                try:
                    tensor_meta = user_meta.as_tensor_output()
                    layers = tensor_meta.get_layers()

                    for layer_name, tensor in layers.items():

                        print("Layer:", layer_name)
                        print("Shape:", tensor.shape)
                        print("Dtype:", tensor.dtype)
                        print("Size:", tensor.size(), "bytes")

                except Exception as exc:
                    print("Tensor extraction failed:", exc)

        print("================================================\n")