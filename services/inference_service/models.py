"""
MODULE: models.py

Purpose:
    Database table of the inference service: jobs (one row per uploaded video).

Responsibilities:
    - One video processing job (InferenceJob).
"""

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from database import Base


class InferenceJob(Base):
    """
    Purpose:
        One video processing job.

    Attributes:
        job_id:
            Primary key; returned to the browser, which polls it.

        status:
            "queued" -> "running" -> "completed" | "failed".

        source_filename:
            The client's file name (display only, never a path).

        frame_stride:
            Detector runs on every Nth frame (the tracker fills gaps).

        save_output:
            Keep the annotated video on disk after the job.

        result:
            InferenceSummary as JSON (frames, detections, violations).

        error_message:
            Why the job failed.

        created_at:
            Upload time (set by the database).

        started_at:
            When the pipeline started (after waiting for the GPU).

        completed_at:
            When it finished or failed.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "jobs"

    job_id = Column(Integer, primary_key=True, autoincrement=True)
    status = Column(String, nullable=False, default="queued")
    source_filename = Column(String, nullable=False)
    frame_stride = Column(Integer, nullable=False)
    save_output = Column(Boolean, nullable=False, default=False)
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
