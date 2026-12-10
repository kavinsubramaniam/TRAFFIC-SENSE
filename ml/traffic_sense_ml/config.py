"""
MODULE: config.py

Purpose:
    Run configuration loaded from ml/configs/*.yaml and validated up front.

    A typo or bad value fails before any download or GPU work starts, instead of
    an hour into training.

Responsibilities:
    - Settings of the ingestion pipeline (configs/ingestion.yaml)
      (IngestionConfig).
    - Settings of one training run (configs/<model>.yaml) (TrainingConfig).
    - Load a YAML file into a config dataclass, with command-line overrides
      (load_config).
"""

from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, TypeVar

import yaml

T = TypeVar("T")


@dataclass
class IngestionConfig:
    """
    Purpose:
        Settings of the ingestion pipeline (configs/ingestion.yaml).

        frame_stride is also the near-duplicate control: consecutive frames are
        almost identical, so keeping every Nth frame avoids labelling copies.

    Attributes:
        video_prefix:
            MinIO folder searched for videos (raw_videos).
        tag_key / tag_value:
            Object tag that marks a video for labelling (data_category=self).
        frame_stride:
            Keep every Nth frame (100).
        frames_prefix:
            MinIO folder for extracted frames.
        roboflow_project:
            Roboflow project to upload to (required).
        upload_log:
            MinIO object holding the upload log CSV.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by load_config() from configs/ingestion.yaml plus CLI
        overrides, checked in __post_init__, and passed as keyword arguments to
        the ingestion pipeline.
    """
    video_prefix: str = "raw_videos"     # MinIO prefix holding source videos
    tag_key: str = "data_category"       # only videos with this object tag ...
    tag_value: str = "self"              # ... set to this value are ingested
    frame_stride: int = 100              # keep every Nth frame
    frames_prefix: str = "frames_for_labeling"
    roboflow_project: str = ""           # where frames are uploaded for labelling
    upload_log: str = "dataset/uploader_log.csv"  # MinIO object tracking uploads

    def __post_init__(self) -> None:
        """
        Purpose:
            Convert types (YAML and CLI values may be strings) and check values.

        Inputs:
            None.

        Process:
            1. Convert frame_stride to int.
            2. Raise ValueError if it is below 1 or roboflow_project is empty.

        Output:
            None.
        """
        self.frame_stride = int(self.frame_stride)
        if self.frame_stride < 1:
            raise ValueError("frame_stride must be >= 1")
        if not self.roboflow_project:
            raise ValueError("roboflow_project is required")


@dataclass
class TrainingConfig:
    """
    Purpose:
        Settings of one training run (configs/<model>.yaml).

        num_classes, imgsz and triton_model must match what the inference service's
        Triton and DeepStream configs expect; export.py checks the output shape.

    Attributes:
        name:
            Run name (also the runs/ folder).
        roboflow_project / dataset_version:
            Which Roboflow dataset to train on.
        num_classes:
            Classes the model predicts (checked against the ONNX output).
        triton_model:
            Triton model folder to deploy into.
        base_model:
            Pretrained weights to fine-tune (yolov8m.pt).
        epochs / patience:
            Training length and early-stopping patience.
        imgsz / batch / workers:
            Input size (multiple of 32), batch size and data loader workers.
        fraction:
            Share of the training data used, in (0, 1].
        device:
            GPU index or "cpu".
        export_opset:
            ONNX opset for the export.

    Main operations:
        - to_dict(): return the config as a plain dict (ZenML step inputs must
          be serializable).

    Lifecycle:
        Created by load_config() from a training YAML plus CLI overrides,
        checked in __post_init__, turned into a dict for ZenML, and rebuilt
        from that dict inside each training step.
    """
    name: str                            # run name, e.g. helmet_detector
    roboflow_project: str
    dataset_version: int
    num_classes: int
    triton_model: str                    # folder in the Triton model repository (inference service)
    base_model: str = "yolov8m.pt"       # pretrained weights, downloaded on first use
    epochs: int = 50
    imgsz: int = 640                     # must match the Triton input (640x640)
    batch: int = 8
    workers: int = 2
    patience: int = 20
    fraction: float = 1.0                # share of the training set to use (smoke tests)
    device: str = "0"                    # "0" for the first GPU, "cpu" for CPU
    export_opset: int = 19               # ONNX opset; must be supported by Triton's ONNX Runtime

    def __post_init__(self) -> None:
        """
        Purpose:
            Convert types (YAML and CLI values may be strings) and check values.

        Inputs:
            None.

        Process:
            1. Convert the numeric fields to int, fraction to float and device
               to str (YAML and CLI values may be strings).
            2. Raise ValueError if imgsz is not a multiple of 32 or fraction is
               not in (0, 1].

        Output:
            None.
        """
        for name in ("dataset_version", "num_classes", "epochs", "imgsz", "batch", "workers", "patience", "export_opset"):
            setattr(self, name, int(getattr(self, name)))
        self.fraction = float(self.fraction)
        self.device = str(self.device)
        # YOLO downsamples by 32, so the input size must divide evenly.
        if self.imgsz % 32:
            raise ValueError("imgsz must be a multiple of 32")
        if not 0 < self.fraction <= 1:
            raise ValueError("fraction must be in (0, 1]")

    def to_dict(self) -> dict[str, Any]:
        """
        Purpose:
            Return the config as a plain dict (ZenML step inputs must be serializable).

        Inputs:
            None.

        Process:
            1. Return every field as a plain dict (dataclasses.asdict).

        Output:
            The config as a plain dict (ZenML step inputs must be
            serializable).
        """
        return asdict(self)


def load_config(path: str | Path, cls: type[T], **overrides: Any) -> T:
    """
    Purpose:
        Load a YAML file into a config dataclass, with command-line overrides.

    Inputs:
        path:
            The YAML file.

        cls:
            IngestionConfig or TrainingConfig.

        **overrides:
            Values from the command line; None means "not given".

    Process:
        1. Read the YAML file (empty file = no keys).
        2. Apply the overrides that are not None.
        3. Raise ValueError for keys the dataclass does not have.
        4. Build and return the dataclass, which validates itself.

    Output:
        The validated config.

        Errors:
            ValueError: For unknown keys (usually a typo) or invalid values.
    """
    data = yaml.safe_load(Path(path).read_text()) or {}
    data.update({k: v for k, v in overrides.items() if v is not None})
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Unknown config keys in {path}: {sorted(unknown)}")
    return cls(**data)
