"""
MODULE: __init__.py

Purpose:
    Business logic of the inference service, one collaborator per module.

    inference_service.py   InferenceService: job lifecycle, ties the rest together
    pipeline_runner.py     runs the DeepStream pipeline, crops evidence images
    job_service.py         JobService: job rows in the database
    evidence_storage.py    EvidenceStorageService: evidence images in MinIO
    violation_producer.py  ViolationEventProducer: violation events on Kafka

Responsibilities:
    - Expose InferenceService, the entry point routes.py uses.
    - Group the collaborators: pipeline runner, job rows, evidence storage and
      the Kafka producer.
"""

from .inference_service import InferenceService

__all__ = ["InferenceService"]
