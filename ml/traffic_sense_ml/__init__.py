"""
MODULE: __init__.py

Purpose:
    Traffic Sense ML: data ingestion and model training pipelines (ZenML).

        ingestion: tagged videos in MinIO -> sampled frames -> Roboflow (labelling)
        training:  Roboflow dataset -> fine-tuned YOLO -> ONNX -> Triton (deploy)

    The trained ONNX models are served by the inference service's DeepStream
    pipeline. Entry points are in ml/scripts/.

Responsibilities:
    - Mark traffic_sense_ml as a package holding settings, clients, config,
      pipelines and steps.
"""
