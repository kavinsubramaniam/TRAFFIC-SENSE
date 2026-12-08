"""
YOLO Training with Custom Dataset and MLflow Logging
Requirements:
    pip install ultralytics mlflow
"""

import os
import yaml
from ultralytics import YOLO
from pathlib import Path
from zenml import step
import logging
import torch.multiprocessing as mp

logging.basicConfig(level=logging.INFO)

# ─────────────────────────────────────────────
# 1.  Configuration
# ─────────────────────────────────────────────
CONFIG = {
    # Model
    "model": "yolov8m.pt",          # pretrained weights  (yolov8n/s/m/l/x.pt)
    "data_yaml": "dataset.yaml",    # path to your dataset YAML

    # Training hyper-params
    "epochs": 50,
    "imgsz": 640,
    "batch": 4,
    "workers": 0,
    "lr0": 0.01,
    "lrf": 0.01,
    "momentum": 0.937,
    "weight_decay": 0.0005,
    "warmup_epochs": 3,
    "conf_thres": 0.25,
    "iou_thres": 0.45,

    # Output
    "project": "runs/train",
    "name": "yolo_custom",
    "device": "0",                  # "0" for GPU, "cpu" for CPU
}


# ─────────────────────────────────────────────
# 3.  Helper – parse Ultralytics results
# ─────────────────────────────────────────────
def parse_results(results):
    """Extract scalar metrics from a YOLO Results object and sanitize names for MLflow."""
    
    def sanitize_key(key: str) -> str:
        """Make metric names MLflow-safe."""
        return (
            key.replace("(", "_")
               .replace(")", "")
               .replace(" ", "_")
        )

    metrics = {}

    # Extract YOLO metrics
    if hasattr(results, "results_dict"):
        for k, v in results.results_dict.items():
            if isinstance(v, (int, float)):
                clean_key = sanitize_key(k)
                metrics[clean_key] = float(v)

    # Extract speed metrics
    if hasattr(results, "speed"):
        for k, v in results.speed.items():
            clean_key = sanitize_key(k)
            metrics[f"speed/{clean_key}"] = float(v)

    return metrics


# ─────────────────────────────────────────────
# 4.  Main training loop
# ─────────────────────────────────────────────
@step(enable_cache=False)
def train_step(dataset_path: str = CONFIG["data_yaml"]):
    mp.freeze_support()   # Ensure dataset path is absolute

    logging.info(f"Starting training with dataset: {dataset_path} and cwd: {os.getcwd()}")

    # ── Load model ────────────────────────────────────────────────────
    model = YOLO(CONFIG["model"])

    # ── Train ─────────────────────────────────────────────────────────
    results = model.train(
        data          = dataset_path + "/data.yaml",
        epochs        = CONFIG["epochs"],
        imgsz         = CONFIG["imgsz"],
        batch         = CONFIG["batch"],
        # lr0           = CONFIG["lr0"],
        # lrf           = CONFIG["lrf"],
        # momentum      = CONFIG["momentum"],
        # weight_decay  = CONFIG["weight_decay"],
        # warmup_epochs = CONFIG["warmup_epochs"],
        project       = CONFIG["project"],
        name          = CONFIG["name"],
        device        = CONFIG["device"],
        exist_ok      = True,
        verbose       = True,
    )
