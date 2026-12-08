from fastapi import HTTPException

from dao import InferenceJobDAO
from schemas import InferenceJobResponse


class JobService:
    def __init__(self):
        self.dao = InferenceJobDAO()

    def create_job(
        self,
        source_filename: str,
        frame_stride: int,
        max_frames: int | None,
        save_output: bool,
    ) -> InferenceJobResponse:
        job = self.dao.create_job(
            source_filename=source_filename,
            frame_stride=frame_stride,
            max_frames=max_frames,
            save_output=save_output,
        )
        return InferenceJobResponse.model_validate(job)

    def get_job(self, job_id: int) -> InferenceJobResponse:
        job = self.dao.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return InferenceJobResponse.model_validate(job)

    def get_jobs(self) -> list[InferenceJobResponse]:
        return [InferenceJobResponse.model_validate(job) for job in self.dao.get_jobs()]

    def mark_running(self, job_id: int) -> None:
        self.dao.mark_running(job_id)

    def mark_completed(self, job_id: int, result: dict) -> None:
        self.dao.mark_completed(job_id, result)

    def mark_failed(self, job_id: int, error_message: str) -> None:
        self.dao.mark_failed(job_id, error_message)
