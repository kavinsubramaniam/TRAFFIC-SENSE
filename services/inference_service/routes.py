import logging

from fastapi import APIRouter, BackgroundTasks, File, UploadFile
from fastapi.responses import Response

from services import InferenceService


logger = logging.getLogger(__name__)
router = APIRouter()
inference_service = InferenceService()


@router.post("/process/video")
async def process_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    frame_stride: int = 5,
    max_frames: int | None = None,
    save_output: bool = False,
):
    logger.info(
        "Incoming video inference request: filename=%s frame_stride=%s max_frames=%s save_output=%s",
        file.filename,
        frame_stride,
        max_frames,
        save_output,
    )
    return await inference_service.create_video_job(
        upload_file=file,
        background_tasks=background_tasks,
        frame_stride=frame_stride,
        max_frames=max_frames,
        save_output=save_output,
    )



@router.get("/evidence")
def get_evidence_image(evidence_url: str):
    logger.info("Incoming evidence download request: evidence_url=%s", evidence_url)
    content, content_type = inference_service.get_evidence_image(evidence_url)
    return Response(content=content, media_type=content_type)


@router.get("/jobs")
def get_jobs():
    logger.info("Incoming jobs list request")
    return inference_service.get_jobs()


@router.get("/jobs/{job_id}")
def get_job(job_id: int):
    logger.info("Incoming job fetch request: job_id=%s", job_id)
    return inference_service.get_job(job_id)
