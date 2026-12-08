from sqlalchemy import text
from datetime import datetime

from sqlalchemy.orm import sessionmaker

from database import Base, engine
from models import InferenceJob


SessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)
with engine.begin() as connection:
    connection.execute(
        text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS save_output BOOLEAN NOT NULL DEFAULT FALSE")
    )


class InferenceJobDAO:
    def create_job(
        self,
        source_filename: str,
        frame_stride: int,
        max_frames: int | None,
        save_output: bool,
    ) -> InferenceJob:
        with SessionLocal() as session:
            job = InferenceJob(
                source_filename=source_filename,
                frame_stride=frame_stride,
                max_frames=max_frames,
                save_output=save_output,
                status="queued",
            )
            session.add(job)
            session.commit()
            session.refresh(job)
            return job

    def get_job(self, job_id: int) -> InferenceJob | None:
        with SessionLocal() as session:
            return session.query(InferenceJob).filter(InferenceJob.job_id == job_id).first()

    def get_jobs(self) -> list[InferenceJob]:
        with SessionLocal() as session:
            return session.query(InferenceJob).order_by(InferenceJob.created_at.desc()).all()

    def mark_running(self, job_id: int) -> InferenceJob | None:
        with SessionLocal() as session:
            job = session.query(InferenceJob).filter(InferenceJob.job_id == job_id).first()
            if job is None:
                return None
            job.status = "running"
            job.started_at = datetime.utcnow()
            session.commit()
            session.refresh(job)
            return job

    def mark_completed(self, job_id: int, result: dict) -> InferenceJob | None:
        with SessionLocal() as session:
            job = session.query(InferenceJob).filter(InferenceJob.job_id == job_id).first()
            if job is None:
                return None
            job.status = "completed"
            job.result = result
            job.error_message = None
            job.completed_at = datetime.utcnow()
            session.commit()
            session.refresh(job)
            return job

    def mark_failed(self, job_id: int, error_message: str) -> InferenceJob | None:
        with SessionLocal() as session:
            job = session.query(InferenceJob).filter(InferenceJob.job_id == job_id).first()
            if job is None:
                return None
            job.status = "failed"
            job.error_message = error_message
            job.completed_at = datetime.utcnow()
            session.commit()
            session.refresh(job)
            return job
