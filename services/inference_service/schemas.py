"""
MODULE: schemas.py

Purpose:
    Response and Kafka event shapes of the inference service (Pydantic).

Responsibilities:
    - A message on the violation_events Kafka topic, consumed by the challan
      service (ViolationEvent).
    - The result of one job, stored in jobs.result and shown on the upload
      page (InferenceSummary).
    - A job as returned by the API (same fields as the jobs table)
      (InferenceJobResponse).
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ViolationEvent(BaseModel):
    """
    Purpose:
        A message on the violation_events Kafka topic, consumed by the challan service.

        Must match ViolationEvent in challan_service/schemas.py. vehicle_number is
        empty: the pipeline does not read number plates, so the verifier enters it
        from the evidence image when confirming (human in the loop).

    Attributes:
        vehicle_number:
            Always None today.

        violation_type:
            e.g. "no_helmet".

        source:
            The uploaded video's file name.

        evidence_url:
            Object name of the evidence image in MinIO.

        confidence_score:
            The model's confidence (0-1).

        timestamp:
            When it was detected.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    vehicle_number: str | None = None
    violation_type: str
    source: str
    evidence_url: str
    confidence_score: float
    timestamp: datetime


class InferenceSummary(BaseModel):
    """
    Purpose:
        The result of one job, stored in jobs.result and shown on the upload page.

    Attributes:
        source:
            The uploaded video's file name.

        processed_frames:
            Frames the pipeline read.

        total_detections:
            Detector boxes over all frames.

        violations:
            The events published for this video.

        output_video_path:
            The annotated video, when save_output was set.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    source: str
    processed_frames: int
    total_detections: int
    violations: list[ViolationEvent]
    output_video_path: str | None = None


class InferenceJobResponse(BaseModel):
    """
    Purpose:
        A job as returned by the API (same fields as the jobs table).

    Attributes:
        job_id:
            Primary key.
        status:
            queued, running, completed or failed.
        source_filename:
            The uploaded file's name.
        frame_stride:
            Detector ran on every Nth frame.
        save_output:
            Whether the annotated video is kept.
        result:
            The InferenceSummary as a dict, once completed.
        error_message:
            Why the job failed, or None.
        created_at / started_at / completed_at:
            When each stage happened.
        model_config:
            from_attributes=True, so it can be built from an ORM row.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    job_id: int
    status: str
    source_filename: str
    frame_stride: int
    save_output: bool
    result: dict | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
