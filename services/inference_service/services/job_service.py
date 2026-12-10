"""
MODULE: job_service.py

Purpose:
    Job rows in the database, returned as API schemas.

    A thin layer over InferenceJobDAO: it converts ORM rows into
    InferenceJobResponse and turns "not found" into HTTP 404.

Responsibilities:
    - Create, read and update inference jobs (JobService).
"""

from fastapi import HTTPException

from dao import InferenceJobDAO
from schemas import InferenceJobResponse


class JobService:
    """
    Purpose:
        Create, read and update inference jobs.

    Attributes:
        dao:
            Reads and writes the jobs table. Injected so tests can pass a fake.

    Main operations:
        - create_job(): create a "queued" job for an upload.
        - get_job(): return one job.
        - get_jobs(): return all jobs, newest first.
        - fail_unfinished_jobs(): mark jobs left queued or running by a previous
          process as failed.
        - mark_running(): set the job to "running" and record the start time.
        - mark_completed(): set the job to "completed" with its result summary
          (JSON).
        - mark_failed(): set the job to "failed" with the error message shown in
          the UI.

    Lifecycle:
        Created once inside the shared InferenceService and kept for the life
        of the process. It holds only its DAO.
    """

    def __init__(self, dao: InferenceJobDAO | None = None):
        """
        Purpose:
            Store the DAO used for job rows.

        Inputs:
            dao:
                An InferenceJobDAO, or a fake in tests; a real one if None.

        Process:
            1. Use the given DAO or create an InferenceJobDAO.

        Output:
            None.
        """
        self.dao = dao or InferenceJobDAO()

    def create_job(self, source_filename: str, frame_stride: int, save_output: bool) -> InferenceJobResponse:
        """
        Purpose:
            Create a "queued" job for an upload.

        Inputs:
            source_filename:
                The client's file name.

            frame_stride:
                Detector runs on every Nth frame.

            save_output:
                Keep the annotated video after the job.

        Process:
            1. Insert a queued job through the DAO.
            2. Return it as InferenceJobResponse.

        Output:
            The new job.
        """
        job = self.dao.create_job(source_filename=source_filename, frame_stride=frame_stride, save_output=save_output)
        return InferenceJobResponse.model_validate(job)

    def get_job(self, job_id: int) -> InferenceJobResponse:
        """
        Purpose:
            Return one job.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Load the job through the DAO.
            2. Raise 404 if it does not exist, otherwise return it as
               InferenceJobResponse.

        Output:
            One job.

            Errors:
                HTTPException: 404 when the job does not exist.
        """
        job = self.dao.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return InferenceJobResponse.model_validate(job)

    def get_jobs(self) -> list[InferenceJobResponse]:
        """
        Purpose:
            Return all jobs, newest first.

        Inputs:
            None.

        Process:
            1. Load every job through the DAO and convert each to
               InferenceJobResponse.

        Output:
            All jobs, newest first.
        """
        return [InferenceJobResponse.model_validate(job) for job in self.dao.get_jobs()]

    def fail_unfinished_jobs(self) -> int:
        """
        Purpose:
            Mark jobs left queued or running by a previous process as failed.

        Inputs:
            None.

        Process:
            1. Mark every queued or running job failed with the restart
               message, through the DAO.
            2. Return how many were marked.

        Output:
            How many jobs were marked.
        """
        return self.dao.fail_unfinished_jobs("Interrupted: the inference service restarted before the job finished")

    def mark_running(self, job_id: int) -> None:
        """
        Purpose:
            Set the job to "running" and record the start time.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Set the job to running through the DAO.

        Output:
            None.
        """
        self.dao.mark_running(job_id)

    def mark_completed(self, job_id: int, result: dict) -> None:
        """
        Purpose:
            Set the job to "completed" with its result summary (JSON).

        Inputs:
            job_id:
                The job's primary key.

            result:
                The InferenceSummary as a JSON-ready dict.

        Process:
            1. Set the job to completed with its result through the DAO.

        Output:
            None.
        """
        self.dao.mark_completed(job_id, result)

    def mark_failed(self, job_id: int, error_message: str) -> None:
        """
        Purpose:
            Set the job to "failed" with the error message shown in the UI.

        Inputs:
            job_id:
                The job's primary key.

            error_message:
                Why the job failed.

        Process:
            1. Set the job to failed with the message through the DAO.

        Output:
            None.
        """
        self.dao.mark_failed(job_id, error_message)
