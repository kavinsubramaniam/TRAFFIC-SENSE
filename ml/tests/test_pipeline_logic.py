"""
MODULE: test_pipeline_logic.py

Purpose:
    Unit tests for the pure logic in the pipelines. No network, GPU or MinIO needed.

    From ml/:  python -m pytest tests

Responsibilities:
    - Check that the YAML configs load, validate and match the Triton models.
    - Check frame sampling, the upload log filter, export helpers and metric
      names.
"""

from pathlib import Path

import pytest

from traffic_sense_ml.config import IngestionConfig, TrainingConfig, load_config
from traffic_sense_ml.settings import ML_ROOT, TRITON_MODEL_REPO
from traffic_sense_ml.steps.ingestion.extract_frames import frame_object_name, sampled_indices
from traffic_sense_ml.steps.ingestion.upload_frames import new_frames
from traffic_sense_ml.steps.training.export import expected_output_shape, triton_model_path, yolo_anchor_count
from traffic_sense_ml.steps.training.fetch_dataset import dataset_object_name
from traffic_sense_ml.steps.training.train import mlflow_safe

CONFIGS = ML_ROOT / "configs"


@pytest.mark.parametrize("name", ["two_wheeler.yaml", "helmet.yaml"])
def test_training_configs_load_and_match_triton(name):
    """Each training config loads and matches its Triton model's class count."""
    cfg = load_config(CONFIGS / name, TrainingConfig)
    assert (TRITON_MODEL_REPO / cfg.triton_model / "config.pbtxt").exists()
    expected = expected_output_shape(cfg.num_classes, cfg.imgsz)
    pbtxt = (TRITON_MODEL_REPO / cfg.triton_model / "config.pbtxt").read_text().replace(" ", "")
    assert f"dims:[{','.join(map(str, expected))}]" in pbtxt


def test_ingestion_config_and_overrides():
    """The ingestion config loads, and a command-line override wins over the YAML."""
    cfg = load_config(CONFIGS / "ingestion.yaml", IngestionConfig, frame_stride="300")
    assert cfg.frame_stride == 300  # CLI strings become ints (old bug: str % str)


def test_invalid_config_values_rejected(tmp_path: Path):
    """Unknown keys and invalid values are refused before any work starts."""
    with pytest.raises(ValueError):
        IngestionConfig(frame_stride=0, roboflow_project="p")
    with pytest.raises(ValueError):
        TrainingConfig(name="m", roboflow_project="p", dataset_version=1, num_classes=1, triton_model="t", imgsz=500)
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: m\nepoch: 3\n")
    with pytest.raises(ValueError, match="Unknown config keys"):
        load_config(bad, TrainingConfig)


def test_frame_sampling():
    """Frame sampling keeps every Nth frame and names frames in video order."""
    assert list(sampled_indices(10, 3)) == [0, 3, 6, 9]
    with pytest.raises(ValueError):
        sampled_indices(10, 0)
    assert frame_object_name("frames", "raw_videos/day1/video105.mp4", 300) == "frames/video105_000300.jpg"


def test_new_frames_skips_logged_and_duplicates():
    """Frames already in the upload log, and repeats, are not uploaded again."""
    log = [{"file_name": "frames/a.jpg", "upload_time": "t"}]
    assert new_frames(["frames/a.jpg", "frames/b.jpg", "frames/b.jpg", "other/a.jpg"], log) == ["frames/b.jpg", "other/a.jpg"]


def test_export_helpers():
    """The expected ONNX shape is [1, 4 + classes, 8400] at 640, and the Triton path layout is right."""
    assert yolo_anchor_count(640) == 8400
    assert expected_output_shape(2, 640) == [1, 6, 8400]
    assert triton_model_path("helmet_detector") == TRITON_MODEL_REPO / "helmet_detector" / "1" / "model.onnx"
    assert dataset_object_name("helmet-detection-tktfc", 2) == "datasets/helmet-detection-tktfc-2.zip"


def test_mlflow_safe_metric_names():
    """Metric names are made MLflow-safe and non-numeric values dropped."""
    assert mlflow_safe({"metrics/mAP50(B)": 0.9, "fitness": 1, "note": "x"}) == {"metrics/mAP50_B": 0.9, "fitness": 1.0}
