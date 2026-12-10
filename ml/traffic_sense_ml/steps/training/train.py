"""
MODULE: train.py

Purpose:
    Step 2 of training: fine-tune a pretrained YOLO model on the dataset.

    Ultralytics logs parameters, metrics and plots to MLflow automatically when
    mlflow is installed (MLFLOW_TRACKING_URI, default ./mlruns).

Responsibilities:
    - Make metric names and values safe for MLflow and JSON (mlflow_safe).
    - Fine-tune the base model on the dataset (ZenML step) (train).
"""

import logging
from pathlib import Path
from typing import Annotated, Any

from zenml import step

from traffic_sense_ml.config import TrainingConfig
from traffic_sense_ml.settings import OUTPUTS_DIR

logger = logging.getLogger(__name__)

RUNS_DIR = OUTPUTS_DIR / "runs"


def mlflow_safe(metrics: dict[str, Any]) -> dict[str, float]:
    """
    Purpose:
        Make metric names and values safe for MLflow and JSON.

        'metrics/mAP50(B)' -> 'metrics/mAP50_B'; non-numeric values are dropped.

    Inputs:
        metrics:
            The trainer's metrics.

    Process:
        1. Keep only numeric values.
        2. Replace brackets and spaces in each name with underscores.
        3. Return name -> float.

    Output:
        Name -> float.
    """
    return {
        k.replace("(", "_").replace(")", "").replace(" ", "_"): float(v)
        for k, v in metrics.items()
        if isinstance(v, (int, float))
    }


@step(enable_cache=False)
def train(dataset_dir: str, config: dict) -> tuple[
    Annotated[str, "best_weights"],
    Annotated[dict, "metrics"],
]:
    """
    Purpose:
        Fine-tune the base model on the dataset (ZenML step).

    Inputs:
        dataset_dir:
            Folder containing data.yaml (from fetch_dataset).

        config:
            TrainingConfig as a dict.

    Process:
        1. Rebuild TrainingConfig from the dict.
        2. Load the base model and train it on the dataset's data.yaml with the
           config's settings, writing runs to RUNS_DIR.
        3. Return the best weights path and the cleaned metrics.

    Output:
        (best_weights, metrics): the path of best.pt and its validation metrics.
    """
    from ultralytics import YOLO  # heavy import, only when the step runs

    cfg = TrainingConfig(**config)
    logger.info("Training %s from %s on %s", cfg.name, cfg.base_model, dataset_dir)
    model = YOLO(cfg.base_model)
    model.train(
        data=str(Path(dataset_dir) / "data.yaml"),
        epochs=cfg.epochs,
        imgsz=cfg.imgsz,
        batch=cfg.batch,
        workers=cfg.workers,
        patience=cfg.patience,
        fraction=cfg.fraction,
        device=cfg.device,
        project=str(RUNS_DIR),
        name=cfg.name,  # Ultralytics appends 2, 3, ... instead of overwriting
    )
    best = Path(model.trainer.best)
    metrics = mlflow_safe(model.trainer.metrics or {})
    logger.info("Best weights: %s, metrics: %s", best, metrics)
    return str(best), metrics
