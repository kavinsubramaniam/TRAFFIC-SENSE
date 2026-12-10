"""
MODULE: run_training.py

Purpose:
    Run the training pipeline for one model.

    From ml/:
        python -m scripts.run_training --config configs/helmet.yaml
        python -m scripts.run_training --config configs/helmet.yaml --epochs 1
        --fraction 0.05   # smoke test
        python -m scripts.run_training --config configs/helmet.yaml --deploy
        # also replace the Triton model

Responsibilities:
    - Parse the arguments, load the config and start one training run
      (main).
"""

import argparse
import logging
from datetime import datetime

from traffic_sense_ml.config import TrainingConfig, load_config


def main() -> None:
    """
    Purpose:
        Parse the arguments, load the config and start one training run.

        ZenML is imported after the arguments are parsed, so --help answers
        instantly; the run name carries the model name and start time.

    Inputs:
        None.

    Process:
        1. Parse --config, --deploy and the optional epochs, fraction and
           device overrides.
        2. Set up logging.
        3. Load and validate TrainingConfig.
        4. Import the ZenML pipeline and run it with a timestamped run name.

    Output:
        None.
    """
    parser = argparse.ArgumentParser(description="Train, export and optionally deploy a YOLO model.")
    parser.add_argument("--config", required=True, help="YAML file in configs/")
    parser.add_argument("--deploy", action="store_true", help="copy the ONNX model into the Triton model repository")
    parser.add_argument("--epochs", type=int, help="override epochs")
    parser.add_argument("--fraction", type=float, help="override the share of training data used")
    parser.add_argument("--device", help='override device, e.g. "0" or "cpu"')
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config, TrainingConfig, epochs=args.epochs, fraction=args.fraction, device=args.device)

    from traffic_sense_ml.pipelines.training import training_pipeline  # imports ZenML

    run_name = f"{cfg.name}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
    training_pipeline.with_options(run_name=run_name)(config=cfg.to_dict(), deploy=args.deploy)


if __name__ == "__main__":
    main()
