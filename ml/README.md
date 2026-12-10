# Traffic Sense ML

Two ZenML pipelines that produce the models served by Triton in the DeepStream inference pipeline:

```
            ingestion pipeline                                   training pipeline
MinIO videos ──► sampled frames ──► Roboflow ──(label, version)──► dataset ──► YOLO fine-tune ──► ONNX ──► Triton
 (tagged)        (every Nth)        (upload)                        (MinIO       (MLflow logs)     (shape    (--deploy)
                                                                     cache)                         checked)
```

| Model | Config | Triton model | Output |
|---|---|---|---|
| Two-wheeler detector (primary) | `configs/two_wheeler.yaml` | `two_wheeler_detector` | `[1, 5, 8400]` |
| Helmet classifier (secondary) | `configs/helmet.yaml` | `helmet_detector` | `[1, 6, 8400]` |

## Layout

```
ml/
├── configs/                 what to run: projects, dataset versions, hyperparameters
├── traffic_sense_ml/
│   ├── settings.py          paths + secrets from the repo-root .env
│   ├── clients.py           MinIO and Roboflow clients (created on first use)
│   ├── config.py            typed, validated configs loaded from YAML
│   ├── workspace.py         per-step temp directories
│   ├── pipelines/           ingestion.py, training.py
│   └── steps/
│       ├── ingestion/       index_videos → extract_frames → upload_frames
│       └── training/        fetch_dataset → train → export_model
├── scripts/                 entry points (run_ingestion, run_training)
├── tests/                   unit tests for pure logic (no network or GPU)
└── outputs/                 git-ignored: datasets/, runs/, deployments/ (MLflow writes mlflow.db, mlruns/ beside it)
```

## Setup

```bash
cd ml && pip install -r requirements.txt && zenml init
```

Required keys in the repo-root `.env`:

| Key | Used by |
|---|---|
| `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_SECURE`, `MINIO_BUCKET_NAME` | everything |
| `ROBOFLOW_API_KEY`, `ROBOFLOW_WORKSPACE_NAME` | frame upload, first download of a dataset version |
| `MLFLOW_TRACKING_URI` (optional) | where Ultralytics logs training runs, default `ml/mlflow.db` + `ml/mlruns/` |

MinIO must be running: `docker compose up -d minio`.

## Running

All commands run from `ml/`.

**Ingestion** samples frames from videos tagged `data_category=self` under `raw_videos/` and uploads the new ones to Roboflow:

```bash
python -m scripts.run_ingestion --config configs/ingestion.yaml
```

**Training** fetches the pinned dataset version, fine-tunes, and exports ONNX into `outputs/runs/<name>/weights/`:

```bash
python -m scripts.run_training --config configs/helmet.yaml
```

Smoke test, 1 epoch on 5% of the data:

```bash
python -m scripts.run_training --config configs/helmet.yaml --epochs 1 --fraction 0.05
```

**Deploying** a trained model to Triton is always explicit:

```bash
python -m scripts.run_training --config configs/helmet.yaml --deploy
```

`--deploy` copies the ONNX to `services/inference_service/pipeline/triton/model_repository/<triton_model>/1/model.onnx` and writes `outputs/deployments/<triton_model>.json` (weights, dataset version, metrics). Restart the inference service to load it. To roll back, restore the previous file: `git checkout -- services/inference_service/pipeline/triton/model_repository/<triton_model>/1/model.onnx`.

**Near-duplicate frames:** ingestion keeps only every `frame_stride`-th frame (100 in `configs/ingestion.yaml`), so consecutive, near-identical frames never reach Roboflow. If labelling still gets too many similar frames, raise `frame_stride`.

**Tests:**

```bash
python -m pytest
```

**Dashboards:** `zenml login --local` for pipeline runs, `mlflow ui --backend-store-uri sqlite:///mlflow.db` (from `ml/`) for training metrics.

## Design notes

- **Config vs. environment.** YAML says *what* to train (reviewed in git), `.env` holds endpoints and secrets. Unknown YAML keys are an error, so typos don't silently fall back to defaults.
- **Reproducible datasets.** Each config pins a Roboflow dataset version. The first fetch caches the export in MinIO (`datasets/<project>-<version>.zip`), so later runs don't depend on Roboflow.
- **Idempotent ingestion.** An upload log in MinIO (`dataset/uploader_log.csv`) records every uploaded frame by object name. Reruns only upload new frames, and progress is saved even if an upload fails halfway.
- **Safe export.** The exported ONNX output shape is checked against what Triton and the DeepStream parser expect before anything is deployed.
