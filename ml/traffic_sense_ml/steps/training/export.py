"""
MODULE: export.py

Purpose:
    Step 3 of training: export ONNX for Triton and, if asked, deploy it.

    The exported model must match what Triton and the DeepStream parser expect:

        input  images  [1, 3, imgsz, imgsz]
        output output0 [1, 4 + num_classes, anchors]   (anchors = 8400 at 640)

    A model with any other shape is refused, so a bad export never reaches the
    inference service.

Responsibilities:
    - Return the number of predictions YOLOv8 makes for an input size
      (yolo_anchor_count).
    - Return the output shape Triton's config.pbtxt expects: [1, 4 +
      classes, anchors] (expected_output_shape).
    - Return where Triton loads a model from:
      <repo>/<model>/<version>/model.onnx (triton_model_path).
    - Read the first output's shape from an ONNX file (weights are not
      loaded) (onnx_output_shape).
    - Export the trained weights to ONNX, check the shape, and optionally
      deploy (ZenML step) (export_model).
"""

import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from zenml import step

from traffic_sense_ml.config import TrainingConfig
from traffic_sense_ml.settings import OUTPUTS_DIR, TRITON_MODEL_REPO

logger = logging.getLogger(__name__)

DEPLOY_RECORDS_DIR = OUTPUTS_DIR / "deployments"


def yolo_anchor_count(imgsz: int) -> int:
    """
    Purpose:
        Return the number of predictions YOLOv8 makes for an input size.

        One per grid cell over the three detection strides (8, 16, 32): at 640 that
        is 80x80 + 40x40 + 20x20 = 8400.

    Inputs:
        imgsz:
            Input width and height in pixels.

    Process:
        1. For each stride (8, 16, 32), count grid cells (imgsz / stride)
           squared.
        2. Return the sum.

    Output:
        The number of predictions YOLOv8 makes for an input size.
    """
    return sum((imgsz // stride) ** 2 for stride in (8, 16, 32))


def expected_output_shape(num_classes: int, imgsz: int) -> list[int]:
    """
    Purpose:
        Return the output shape Triton's config.pbtxt expects: [1, 4 + classes,
        anchors].

    Inputs:
        num_classes:
            Classes the model predicts.

        imgsz:
            Square input size in pixels.

    Process:
        1. Return [1, 4 box values + num_classes, anchor count].

    Output:
        The output shape Triton's config.pbtxt expects: [1, 4 + classes,
        anchors].
    """
    return [1, 4 + num_classes, yolo_anchor_count(imgsz)]


def triton_model_path(triton_model: str, version: int = 1) -> Path:
    """
    Purpose:
        Return where Triton loads a model from: <repo>/<model>/<version>/model.onnx.

    Inputs:
        triton_model:
            Model folder name in the Triton repository.

        version:
            Triton version folder (1 by default).

    Process:
        1. Join TRITON_MODEL_REPO / model / version / model.onnx.

    Output:
        Where Triton loads a model from: <repo>/<model>/<version>/model.onnx.
    """
    return TRITON_MODEL_REPO / triton_model / str(version) / "model.onnx"


def onnx_output_shape(onnx_path: str | Path) -> list[int]:
    """
    Purpose:
        Read the first output's shape from an ONNX file (weights are not loaded).

    Inputs:
        onnx_path:
            The exported ONNX file.

    Process:
        1. Load the graph without weights.
        2. Return the first output's dimensions.

    Output:
        The first output's dimensions, e.g. [1, 6, 8400].
    """
    import onnx

    model = onnx.load(str(onnx_path), load_external_data=False)
    return [d.dim_value for d in model.graph.output[0].type.tensor_type.shape.dim]


@step(enable_cache=False)
def export_model(best_weights: str, metrics: dict, config: dict, deploy: bool = False) -> str:
    """
    Purpose:
        Export the trained weights to ONNX, check the shape, and optionally
        deploy (ZenML step).

        Deploying copies the file into the Triton model repository and writes a
        record (weights, dataset, metrics) to outputs/deployments/<model>.json.

    Inputs:
        best_weights:
            Path of best.pt from train.

        metrics:
            Validation metrics from train (stored in the record).

        config:
            TrainingConfig as a dict.

        deploy:
            Replace the model the inference service serves.

    Process:
        1. Export the best weights to ONNX (fixed batch 1, config imgsz and
           opset).
        2. Raise if the output shape differs from what the C++ parser and
           Triton expect.
        3. Without --deploy, return the ONNX path.
        4. With --deploy, copy it into the existing Triton model folder, write
           a deploy record (weights, dataset, metrics), and return the target
           path.

    Output:
        The exported ONNX path (the Triton copy when deploy=True).

        Errors:
            ValueError: When the output shape doesn't match.
            FileNotFoundError: When the Triton model folder doesn't exist.
    """
    from ultralytics import YOLO

    cfg = TrainingConfig(**config)
    onnx_path = Path(
        YOLO(best_weights).export(
            format="onnx", imgsz=cfg.imgsz, opset=cfg.export_opset,
            # Fixed batch 1 and fixed size: Triton's config.pbtxt declares static shapes.
            simplify=True, dynamic=False, batch=1,
        )
    )

    shape, expected = onnx_output_shape(onnx_path), expected_output_shape(cfg.num_classes, cfg.imgsz)
    if shape != expected:
        raise ValueError(f"Exported output shape {shape} != expected {expected} for Triton")
    logger.info("Exported %s with output %s", onnx_path, shape)

    if not deploy:
        logger.info("Not deployed. Re-run with --deploy to replace the Triton model.")
        return str(onnx_path)

    target = triton_model_path(cfg.triton_model)
    if not target.parent.parent.exists():
        raise FileNotFoundError(f"No Triton model folder {target.parent.parent}")
    target.parent.mkdir(exist_ok=True)
    shutil.copy2(onnx_path, target)

    DEPLOY_RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "triton_model": cfg.triton_model,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "weights": best_weights,
        "dataset": f"{cfg.roboflow_project}-{cfg.dataset_version}",
        "base_model": cfg.base_model,
        "metrics": metrics,
    }
    (DEPLOY_RECORDS_DIR / f"{cfg.triton_model}.json").write_text(json.dumps(record, indent=2))
    logger.info("Deployed to %s (restart the inference service to load it)", target)
    return str(target)
