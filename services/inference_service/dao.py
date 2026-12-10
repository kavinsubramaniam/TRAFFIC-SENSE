"""
MODULE: dao.py

Purpose:
    Database reads and writes for inference jobs (the data access layer).

    A job moves through queued -> running -> completed | failed. JobService
    calls these methods and never touches SQLAlchemy directly, so tests can swap
    this class for a fake.

Responsibilities:
    - Read and write the jobs table (InferenceJobDAO).
"""

from datetime import datetime, timezone

from sqlalchemy.orm import sessionmaker

from database import engine
from models import InferenceJob

# Session factory. autoflush=False: nothing is sent to the database until an
# explicit commit or query, which keeps each method's effect predictable.
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class InferenceJobDAO:
    """
    Purpose:
        Read and write the jobs table.

        Each method opens its own short session and closes it before returning.
        Timestamps are stored in UTC.

    Attributes:
        None:
            No state; every method opens its own database session.

    Main operations:
        - create_job(): insert a new job with status "queued" and return it.
        - get_job(): return the job with this ID, or None.
        - get_jobs(): return all jobs, newest first.
        - update_job(): set the given columns on a job (used for every status
          change).
        - fail_unfinished_jobs(): mark every queued or running job as failed, in
          one UPDATE.
        - mark_running(): set status "running" and started_at.
        - mark_completed(): set status "completed", the result JSON and
          completed_at.
        - mark_failed(): set status "failed", the error message and
          completed_at.

    Lifecycle:
        Created once inside JobService, which lives in the shared
        InferenceService for the life of the process. It holds no state; each
        method opens a session, does one unit of work and closes the session.
    """

    def create_job(self, source_filename: str, frame_stride: int, save_output: bool) -> InferenceJob:
        """
        Purpose:
            Insert a new job with status "queued" and return it.

        Inputs:
            source_filename:
                The client's file name.

            frame_stride:
                Detector runs on every Nth frame.

            save_output:
                Keep the annotated video after the job.

        Process:
            1. Open a session and add a job with status queued.
            2. Commit, reload to get the generated ID, and return the job.

        Output:
            The new job, with its generated ID.
        """
        with SessionLocal() as session:
            job = InferenceJob(source_filename=source_filename, frame_stride=frame_stride,
                               save_output=save_output, status="queued")
            session.add(job)
            session.commit()
            session.refresh(job)
            return job

    def get_job(self, job_id: int) -> InferenceJob | None:
        """
        Purpose:
            Return the job with this ID, or None.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Open a session, load the job by primary key, and return it or
               None.

        Output:
            The job with this ID, or None.
        """
        with SessionLocal() as session:
            return session.get(InferenceJob, job_id)

    def get_jobs(self) -> list[InferenceJob]:
        """
        Purpose:
            Return all jobs, newest first.

        Inputs:
            None.

        Process:
            1. Open a session and query every job, newest created_at first.

        Output:
            All jobs, newest first.
        """
        with SessionLocal() as session:
            return session.query(InferenceJob).order_by(InferenceJob.created_at.desc()).all()

    def update_job(self, job_id: int, **fields) -> InferenceJob | None:
        """
        Purpose:
            Set the given columns on a job (used for every status change).

        Inputs:
            job_id:
                The job to change.

            **fields:
                Column values.

        Process:
            1. Open a session and load the job (return None if missing).
            2. Set each given column.
            3. Commit, reload and return the job.

        Output:
            The updated job, or None when it does not exist.
        """
        with SessionLocal() as session:
            job = session.get(InferenceJob, job_id)
            if job is None:
                return None
            for name, value in fields.items():
                setattr(job, name, value)
            session.commit()
            session.refresh(job)
            return job

    def fail_unfinished_jobs(self, reason: str) -> int:
        """
        Purpose:
            Mark every queued or running job as failed, in one UPDATE.

            Called at startup: background jobs live in the API process, so after a
            restart nothing will ever finish them, and they would otherwise show
            "running" forever.

        Inputs:
            reason:
                The error message stored on each job.

        Process:
            1. Run one UPDATE setting status failed, the reason and
               completed_at on every queued or running job.
            2. Commit and return the number of rows changed.

        Output:
            How many jobs were marked.
        """
        with SessionLocal() as session:
            count = (session.query(InferenceJob)
                     .filter(InferenceJob.status.in_(["queued", "running"]))
                     .update({"status": "failed", "error_message": reason,
                              "completed_at": datetime.now(timezone.utc)}, synchronize_session=False))
            session.commit()
            return count

    def mark_running(self, job_id: int) -> None:
        """
        Purpose:
            Set status "running" and started_at.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Update the job: status running, started_at now (UTC).

        Output:
            None.
        """
        self.update_job(job_id, status="running", started_at=datetime.now(timezone.utc))

    def mark_completed(self, job_id: int, result: dict) -> None:
        """
        Purpose:
            Set status "completed", the result JSON and completed_at.

        Inputs:
            job_id:
                The job's primary key.

            result:
                The InferenceSummary as a JSON-ready dict.

        Process:
            1. Update the job: status completed, the result, no error,
               completed_at now (UTC).

        Output:
            None.
        """
        self.update_job(job_id, status="completed", result=result, error_message=None,
                        completed_at=datetime.now(timezone.utc))

    def mark_failed(self, job_id: int, error_message: str) -> None:
        """
        Purpose:
            Set status "failed", the error message and completed_at.

        Inputs:
            job_id:
                The job's primary key.

            error_message:
                Why the job failed (shown in the UI).

        Process:
            1. Update the job: status failed, the error message, completed_at
               now (UTC).

        Output:
            None.
        """
        self.update_job(job_id, status="failed", error_message=error_message,
                        completed_at=datetime.now(timezone.utc))
