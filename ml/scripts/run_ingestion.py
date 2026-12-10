"""
MODULE: run_ingestion.py

Purpose:
    Run the data ingestion pipeline.

    From ml/:
        python -m scripts.run_ingestion --config configs/ingestion.yaml
        python -m scripts.run_ingestion --config configs/ingestion.yaml
        --frame-stride 300

Responsibilities:
    - Parse the arguments, load the config and start one ingestion run
      (main).
"""

import argparse
import logging
from dataclasses import asdict
from datetime import datetime

from traffic_sense_ml.config import IngestionConfig, load_config


def main() -> None:
    """
    Purpose:
        Parse the arguments, load the config and start one ingestion run.

        ZenML is imported after the arguments are parsed, so --help answers
        instantly; the run name carries the start time to tell runs apart.

    Inputs:
        None.

    Process:
        1. Parse --config and the optional --frame-stride override.
        2. Set up logging.
        3. Load and validate IngestionConfig.
        4. Import the ZenML pipeline and run it with a timestamped run name.

    Output:
        None.
    """
    parser = argparse.ArgumentParser(description="Sample frames from tagged videos and upload them for labelling.")
    parser.add_argument("--config", required=True, help="YAML file in configs/")
    parser.add_argument("--frame-stride", type=int, help="override: keep every Nth frame")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config, IngestionConfig, frame_stride=args.frame_stride)

    from traffic_sense_ml.pipelines.ingestion import ingestion_pipeline  # imports ZenML

    run_name = f"data_ingestion_{datetime.now():%Y-%m-%d_%H-%M-%S}"
    ingestion_pipeline.with_options(run_name=run_name)(**asdict(cfg))


if __name__ == "__main__":
    main()
