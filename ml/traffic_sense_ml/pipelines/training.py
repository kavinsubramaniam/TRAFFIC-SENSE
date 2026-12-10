"""
MODULE: training.py

Purpose:
    Training pipeline: dataset version -> fine-tuned YOLO -> ONNX (-> Triton
    with deploy=True).

Responsibilities:
    - Fetch the dataset, train, then export (and optionally deploy) the
      model (training_pipeline).
"""

from zenml import pipeline

from traffic_sense_ml.steps.training.export import export_model
from traffic_sense_ml.steps.training.fetch_dataset import fetch_dataset
from traffic_sense_ml.steps.training.train import train


@pipeline(name="training")
def training_pipeline(config: dict, deploy: bool = False) -> None:
    """
    Purpose:
        Fetch the dataset, train, then export (and optionally deploy) the model.

    Inputs:
        config:
            TrainingConfig as a dict.

        deploy:
            Copy the ONNX model into the Triton model repository.

    Process:
        1. Get the dataset (fetch_dataset).
        2. Train YOLO on it (train).
        3. Export to ONNX, check the shape, and deploy if asked (export_model).

    Output:
        None.
    """
    dataset_dir = fetch_dataset(project=config["roboflow_project"], version=config["dataset_version"])
    best_weights, metrics = train(dataset_dir=dataset_dir, config=config)
    export_model(best_weights=best_weights, metrics=metrics, config=config, deploy=deploy)
