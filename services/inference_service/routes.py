"""
MODULE: routes.py

Purpose:
    HTTP routes of the inference service (mounted under /inference_service).

    All routes are for staff (admin or validator):

        POST /process/video    upload a video (browser -> this service directly)
        GET  /jobs             list jobs, newest first          (via the gateway)
        GET  /jobs/{job_id}    one job with its result          (via the gateway)
        GET  /evidence         one evidence image               (via the gateway)

Responsibilities:
    - Return the one shared InferenceService (tests override this
      dependency) (get_inference_service).
    - Queue a video for processing and return at once (process_video).
    - List all jobs, newest first (get_jobs).
    - Return one job with its status and, when finished, its result
      (get_job).
    - Return one evidence image (opened from the staff dashboard)
      (get_evidence).
"""

from functools import lru_cache

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from fastapi.responses import Response

from auth import STAFF, Identity, require_roles
from schemas import InferenceJobResponse
from services import InferenceService

router = APIRouter()

# Every route here is for staff; built once and reused.
staff_only = require_roles(*STAFF)


@lru_cache(maxsize=1)
def get_inference_service() -> InferenceService:
    """
    Purpose:
        Return the one shared InferenceService (tests override this dependency).

        lru_cache makes it a lazily created singleton: the Kafka producer and MinIO
        client are built once, on first use, not per request.

    Inputs:
        None.

    Process:
        1. Build an InferenceService on the first call.
        2. Return the same instance on every later call (lru_cache).

    Output:
        The one shared InferenceService (tests override this dependency).
    """
    return InferenceService()


@router.post("/process/video", response_model=InferenceJobResponse, status_code=202)
async def process_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    frame_stride: int = Query(5, ge=1, le=30, description="run the detector on every Nth frame"),
    save_output: bool = Query(False, description="keep the annotated video on disk"),
    _: Identity = Depends(staff_only),
    inference_service: InferenceService = Depends(get_inference_service),
):
    """
    Purpose:
        Queue a video for processing and return at once.

    Inputs:
        background_tasks:
            FastAPI runs the job here after the response is sent.

        file:
            The uploaded video (streamed to a temp file, not held in memory).

        frame_stride:
            Run the detector on every Nth frame (1-30); the tracker follows
            vehicles in between.

        save_output:
            Keep the annotated video on disk after the job.

        _:
            The caller; only checked for its role.

        inference_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency, from the cookie).
        2. Validate frame_stride (1-30) from the query string.
        3. Hand the upload to InferenceService, which saves it, creates the job
           and schedules it.
        4. Return 202 with the queued job.

    Output:
        202 with the queued job; poll GET /jobs/{job_id} for the result.

        Errors:
            HTTPException: 400 unsupported file type, 413 file too large.
    """
    return await inference_service.create_video_job(file, background_tasks, frame_stride, save_output)


@router.get("/jobs", response_model=list[InferenceJobResponse])
def get_jobs(
    _: Identity = Depends(staff_only),
    inference_service: InferenceService = Depends(get_inference_service),
):
    """
    Purpose:
        List all jobs, newest first.

    Inputs:
        _:
            The caller; only checked for its role.

        inference_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency).
        2. Return every job from InferenceService.

    Output:
        All jobs, newest first.
    """
    return inference_service.get_jobs()


@router.get("/jobs/{job_id}", response_model=InferenceJobResponse)
def get_job(
    job_id: int,
    _: Identity = Depends(staff_only),
    inference_service: InferenceService = Depends(get_inference_service),
):
    """
    Purpose:
        Return one job with its status and, when finished, its result.

    Inputs:
        job_id:
            The job to read.

        _:
            The caller; only checked for its role.

        inference_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency).
        2. Return the job (404 if unknown).

    Output:
        One job with its status and, when finished, its result.

        Errors:
            HTTPException: 404 when the job does not exist.
    """
    return inference_service.get_job(job_id)


@router.get("/evidence")
def get_evidence(
    evidence_url: str,
    _: Identity = Depends(staff_only),
    inference_service: InferenceService = Depends(get_inference_service),
):
    """
    Purpose:
        Return one evidence image (opened from the staff dashboard).

        Only objects under violations/ can be read, so this route cannot be used to
        fetch other files from the bucket.

    Inputs:
        evidence_url:
            The object name stored on the violation.

        _:
            The caller; only checked for its role.

        inference_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency).
        2. Read the image from MinIO (404 outside violations/ or if missing).
        3. Return it with private caching and X-Content-Type-Options: nosniff.

    Output:
        The JPEG bytes.

        Errors:
            HTTPException: 404 when it does not exist or is not evidence.
    """
    content, content_type = inference_service.get_evidence_image(evidence_url)
    return Response(content=content, media_type=content_type, headers={
        "Cache-Control": "private, max-age=3600",  # personal data: browser cache only, never shared caches
        "X-Content-Type-Options": "nosniff",       # the browser must treat it as the declared image type
    })
