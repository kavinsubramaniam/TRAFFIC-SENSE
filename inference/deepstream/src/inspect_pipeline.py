
import numpy as np

from pyservicemaker import Pipeline, Probe, BatchMetadataOperator


class TensorInspector(BatchMetadataOperator):

    def __init__(self):
        super().__init__()

        self.frames_seen = 0
        self.tensors_seen = 0

        self.max_confidences = []

        # Keep the frame with the highest detection confidence.
        self.best_frame = None
        self.best_confidence = -1.0

    def handle_metadata(self, batch_meta):

        for frame_meta in batch_meta.frame_items:

            for user_meta in frame_meta.tensor_items:

                tensor_output = user_meta.as_tensor_output()
                output_layers = tensor_output.get_layers()

                if "output0" not in output_layers:
                    continue

                # Extract the YOLO output tensor.
                output = np.from_dlpack(
                    output_layers["output0"]
                )

                if output.shape != (5, 8400):
                    print(
                        f"Unexpected tensor shape: {output.shape}"
                    )
                    continue

                confidence = output[4]

                max_confidence = float(confidence.max())

                self.frames_seen += 1
                self.tensors_seen += 1

                self.max_confidences.append(max_confidence)

                # Keep a copy of the best prediction frame.
                if max_confidence > self.best_confidence:

                    self.best_confidence = max_confidence

                    self.best_frame = {
                        "frame_number": frame_meta.frame_number,
                        "source_id": frame_meta.source_id,

                        "source_width": frame_meta.source_width,
                        "source_height": frame_meta.source_height,

                        "pipeline_width": frame_meta.pipeline_width,
                        "pipeline_height": frame_meta.pipeline_height,

                        "output": output.copy(),
                    }

                if self.frames_seen % 100 == 0:
                    print(
                        f"Frames: {self.frames_seen} | "
                        f"Current max confidence: {max_confidence:.6f} | "
                        f"Best confidence so far: {self.best_confidence:.6f}"
                    )

    def print_summary(self):

        print("\n" + "=" * 60)
        print("          TRAFFICSENSE YOLO PREDICTION INSPECTOR")
        print("=" * 60)

        print(f"Frames inspected: {self.frames_seen}")
        print(f"Tensors received: {self.tensors_seen}")

        if not self.max_confidences:
            print("No inference tensors received.")
            return

        scores = np.asarray(
            self.max_confidences,
            dtype=np.float32
        )

        print("\nCONFIDENCE SUMMARY")
        print(f"Mean:   {scores.mean():.6f}")
        print(f"Median: {np.median(scores):.6f}")
        print(f"Maximum: {scores.max():.6f}")

        print("\n" + "=" * 60)
        print("          BEST FRAME PREDICTIONS")
        print("=" * 60)

        if self.best_frame is None:
            print("No valid frame available.")
            return

        frame = self.best_frame
        output = frame["output"]

        print(f"Frame number: {frame['frame_number']}")
        print(f"Source ID: {frame['source_id']}")

        print(
            f"Original frame dimensions: "
            f"{frame['source_width']} x {frame['source_height']}"
        )

        print(
            f"Pipeline dimensions: "
            f"{frame['pipeline_width']} x "
            f"{frame['pipeline_height']}"
        )

        print(f"Output tensor shape: {output.shape}")

        # Get indices of the five highest-confidence predictions.
        confidence = output[4]

        top_indices = np.argsort(confidence)[-5:][::-1]

        print("\nTOP 5 PREDICTIONS")
        print("-" * 60)

        print(
            f"{'Rank':<8}"
            f"{'Index':<10}"
            f"{'CX':<12}"
            f"{'CY':<12}"
            f"{'Width':<12}"
            f"{'Height':<12}"
            f"{'Confidence':<12}"
        )

        for rank, index in enumerate(top_indices, start=1):

            cx = float(output[0, index])
            cy = float(output[1, index])
            width = float(output[2, index])
            height = float(output[3, index])
            score = float(output[4, index])

            print(
                f"{rank:<8}"
                f"{index:<10}"
                f"{cx:<12.2f}"
                f"{cy:<12.2f}"
                f"{width:<12.2f}"
                f"{height:<12.2f}"
                f"{score:<12.6f}"
            )

        print("-" * 60)

        print("\nCOORDINATE RANGE")

        print(
            f"CX: {output[0].min():.2f} to "
            f"{output[0].max():.2f}"
        )

        print(
            f"CY: {output[1].min():.2f} to "
            f"{output[1].max():.2f}"
        )

        print(
            f"Width: {output[2].min():.2f} to "
            f"{output[2].max():.2f}"
        )

        print(
            f"Height: {output[3].min():.2f} to "
            f"{output[3].max():.2f}"
        )

        print("=" * 60)


def main():

    config_path = (
        "/workspace/TRAFFIC-SENSE/"
        "inference/deepstream/configs/"
        "traffic_sense_service.yaml"
    )

    pipeline = Pipeline(
        "trafficsense",
        config_path
    )

    inspector = TensorInspector()

    pipeline.attach(
        "infer",
        Probe("tensor_inspector", inspector)
    ).start().wait()

    inspector.print_summary()


if __name__ == "__main__":
    main()
