"""
MODULE: inference_service.py

Purpose:
    Run uploaded videos through the DeepStream pipeline and report violations.

    Flow of one upload:

        1. create_video_job (during the request): stream the upload to a temp
           file (size-limited), create a "queued" job row, schedule the job in
           the background and return 202 immediately.
        2. run_video_job (background, one at a time): run DeepStream, pick each
           violation's evidence image from the original video (the sharpest
           candidate frame), upload it to MinIO, publish a Kafka event, and
           store the summary on the job ("completed") or the error ("failed").

    Number plates are not read here. Events carry no vehicle number; the verifier
    reads the plate from the evidence image and enters it when confirming the
    violation in the challan service (human in the loop).

    Detection, tracking and helmet classification happen in DeepStream
    (pipeline/deepstream, called through pipeline_runner.py).

Responsibilities:
    - Write an uploaded file to disk in chunks, never holding it in memory
      (save_upload).
    - Own the job lifecycle and tie the collaborators together
      (InferenceService).
"""

import logging
import os
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import BackgroundTasks, HTTPException, UploadFile

from schemas import InferenceJobResponse, InferenceSummary, ViolationEvent

from .evidence_storage import EvidenceStorageService
from .job_service import JobService
from .pipeline_runner import best_evidence, run_pipeline
from .violation_producer import ViolationEventProducer

logger = logging.getLogger(__name__)

SERVICE_ROOT = Path(__file__).resolve().parents[1]
CHUNK_SIZE = 1024 * 1024  # stream uploads to disk 1 MB at a time
VIDEO_SUFFIXES = {".mp4", ".mov", ".avi", ".mkv"}

# One DeepStream run at a time. FastAPI runs background tasks in a thread pool,
# so several uploads would otherwise start several pipelines on one GPU and run
# it out of memory. Later jobs wait here with status "queued".
GPU_LOCK = threading.Lock()


async def save_upload(upload_file: UploadFile, destination: Path, max_bytes: int) -> int:
    """
    Purpose:
        Write an uploaded file to disk in chunks, never holding it in memory.

    Inputs:
        upload_file:
            The incoming upload.

        destination:
            Where to write it.

        max_bytes:
            Size limit (MAX_UPLOAD_MB).

    Process:
        1. Read the upload in CHUNK_SIZE pieces and write each to the
           destination.
        2. Count the bytes; past max_bytes, close and delete the partial file
           and raise 413.
        3. Return the total size.

    Output:
        Bytes written.

        Errors:
            HTTPException: 413 when the upload is larger than max_bytes; the
                partial file is removed first.
    """
    written = 0
    with destination.open("wb") as out:
        while chunk := await upload_file.read(CHUNK_SIZE):
            written += len(chunk)
            if written > max_bytes:
                out.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"Video larger than {max_bytes // (1024 * 1024)} MB")
            out.write(chunk)
    return written


class InferenceService:
    """
    Purpose:
        Own the job lifecycle and tie the collaborators together.

        Every collaborator is injectable so tests can pass fakes.

    Attributes:
        job_service:
            Job rows in the database.

        evidence_storage:
            Evidence images in MinIO.

        event_producer:
            Violation events to Kafka.

        default_frame_stride:
            Used when the upload gives none.

        max_upload_bytes:
            Largest accepted upload.

        output_dir:
            Where each job's working files go (job_<id>/).

    Main operations:
        - create_video_job(): accept a video and queue it for processing.
        - run_video_job(): process one video in the background, after the
          response was sent.
        - report_violation(): turn one pipeline violation into stored evidence
          and a Kafka event.
        - get_evidence_image(): return (image bytes, content type) for an
          evidence object name.
        - get_jobs(): return all jobs, newest first.
        - get_job(): return one job; raises 404 when it does not exist.

    Lifecycle:
        Created once, on the first request, by get_inference_service()
        (lru_cache) and shared by every request and background job until the
        process stops. Tests build their own with fakes.
    """

    def __init__(
        self,
        job_service: JobService | None = None,
        evidence_storage: EvidenceStorageService | None = None,
        event_producer: ViolationEventProducer | None = None,
    ):
        """
        Purpose:
            Wire the collaborators and read the job settings.

        Inputs:
            job_service:
                Job rows; a real JobService if None.

            evidence_storage:
                MinIO evidence; a real EvidenceStorageService if None.

            event_producer:
                Kafka events; a real ViolationEventProducer if None.

        Process:
            1. Use each given collaborator or create the real one.
            2. Read INFERENCE_FRAME_STRIDE, MAX_UPLOAD_MB and
               INFERENCE_OUTPUT_DIR.

        Output:
            None.
        """
        self.job_service = job_service or JobService()
        self.evidence_storage = evidence_storage or EvidenceStorageService()
        self.event_producer = event_producer or ViolationEventProducer()
        self.default_frame_stride = int(os.getenv("INFERENCE_FRAME_STRIDE", "5"))
        self.max_upload_bytes = int(os.getenv("MAX_UPLOAD_MB", "500")) * 1024 * 1024
        self.output_dir = Path(os.getenv("INFERENCE_OUTPUT_DIR", SERVICE_ROOT / "outputs")).resolve()

    async def create_video_job(
        self,
        upload_file: UploadFile,
        background_tasks: BackgroundTasks,
        frame_stride: int | None = None,
        save_output: bool = False,
    ) -> InferenceJobResponse:
        """
        Purpose:
            Accept a video and queue it for processing.

        Inputs:
            upload_file:
                The uploaded video.

            background_tasks:
                Where the job is scheduled to run after the response.

            frame_stride:
                Detector runs on every Nth frame; default from settings.

            save_output:
                Keep the annotated video after the job.

        Process:
            1. Refuse file types other than VIDEO_SUFFIXES (400).
            2. Create a random temp file and stream the upload into it (413 if
               too large).
            3. Create the queued job row; on any failure delete the temp file.
            4. Schedule run_video_job to run after the response, and return the
               job.

        Output:
            The new job (status "queued"). Poll GET /jobs/{id} for the result.

            Errors:
                HTTPException: 400 unsupported file type, 413 file too large.
        """
        source_name = os.path.basename(upload_file.filename or "video.mp4")
        suffix = Path(source_name).suffix.lower()
        if suffix not in VIDEO_SUFFIXES:
            raise HTTPException(status_code=400, detail=f"Unsupported file type; use one of {sorted(VIDEO_SUFFIXES)}")

        stride = max(1, frame_stride or self.default_frame_stride)
        # A random, private temp file name: the client's filename is never used
        # as a path (it could contain "../"). mkstemp also opens the file; we
        # close that handle because save_upload reopens it by path.
        fd, temp_name = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            size = await save_upload(upload_file, temp_path, self.max_upload_bytes)
            job = self.job_service.create_job(source_filename=source_name, frame_stride=stride, save_output=save_output)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        finally:
            await upload_file.close()

        # Runs after the 202 response is sent, in FastAPI's thread pool, so the
        # browser doesn't wait minutes for DeepStream. It owns temp_path from here
        # and deletes it when the job ends.
        background_tasks.add_task(self.run_video_job, job.job_id, temp_path, source_name, stride, save_output)
        logger.info("Queued job %s: %s (%.1f MB, stride %s)", job.job_id, source_name, size / 1e6, stride)
        return job

    def run_video_job(self, job_id: int, video_path: Path, source_name: str, frame_stride: int,
                      save_output: bool) -> None:
        """
        Purpose:
            Process one video in the background, after the response was sent.

            Waits for GPU_LOCK (one pipeline at a time) while the job stays "queued".
            Never raises: any error marks the job failed with its message.

        Inputs:
            job_id:
                The job row to update.

            video_path:
                The temp file holding the upload; always deleted at the end.

            source_name:
                The client's file name (for the summary and events).

            frame_stride:
                Detector runs on every Nth frame.

            save_output:
                Keep the annotated video; otherwise job_dir is deleted.

        Process:
            1. Wait for GPU_LOCK so only one pipeline runs at a time (the job
               stays queued).
            2. Run _process with this job's working folder.

        Output:
            None.
        """
        job_dir = self.output_dir / f"job_{job_id}"
        with GPU_LOCK:
            self._process(job_id, video_path, source_name, frame_stride, save_output, job_dir)

    def _process(self, job_id: int, video_path: Path, source_name: str, frame_stride: int,
                 save_output: bool, job_dir: Path) -> None:
        """
        Purpose:
            Run the pipeline and report the results (called while holding GPU_LOCK).

        Inputs:
            job_id:
                The job row to update.

            video_path:
                The temp file holding the upload.

            source_name:
                The client's file name.

            frame_stride:
                Detector runs on every Nth frame.

            save_output:
                Keep the annotated video.

            job_dir:
                This job's working folder.

        Process:
            1. Mark the job running.
            2. Run DeepStream: detect, track and classify; returns violation
               records.
            3. Pick each violation's evidence crop from the original upload.
            4. Store each evidence image and publish its event.
            5. Save the summary shown on the upload page (completed), or the
               error message (failed).
            6. Always delete the upload; delete the job folder unless
               save_output is set.

        Output:
            None.
        """
        self.job_service.mark_running(job_id)
        try:
            # 1. DeepStream: detect, track and classify; returns violation records.
            result = run_pipeline(video_path, job_dir, frame_stride)
            # Evidence from the original upload (full resolution, nothing drawn),
            # not the annotated output: plates must be readable by the verifier.
            images = best_evidence(video_path, result.violations)
            # 2. Store each evidence image and publish its event.
            violations = [self.report_violation(v, image, source_name)
                          for v, image in zip(result.violations, images)]
            # 3. Save the summary shown in the upload page.
            summary = InferenceSummary(
                source=source_name,
                processed_frames=result.frames,
                total_detections=result.detections,
                violations=violations,
                output_video_path=str(result.output_video) if save_output else None,
            )
            self.job_service.mark_completed(job_id, summary.model_dump(mode="json"))
            logger.info("Job %s completed: %s frames, %s violations", job_id, result.frames, len(violations))
        except Exception as exc:
            logger.exception("Job %s failed", job_id)
            self.job_service.mark_failed(job_id, str(exc))
        finally:
            video_path.unlink(missing_ok=True)
            if not save_output:
                shutil.rmtree(job_dir, ignore_errors=True)

    def report_violation(self, violation: dict, evidence: np.ndarray, source_name: str) -> ViolationEvent:
        """
        Purpose:
            Turn one pipeline violation into stored evidence and a Kafka event.

        Inputs:
            violation:
                The violation record from the pipeline.

            evidence:
                The evidence crop (BGR image).

            source_name:
                The uploaded video's file name.

        Process:
            1. Upload the image; 2. publish the event for the challan service. No
               vehicle_number: the verifier adds it when confirming.

        Output:
            The published event (also kept in the job summary).
        """
        # 1. Upload the image; 2. publish the event for the challan service.
        # No vehicle_number: the verifier adds it when confirming.
        event = ViolationEvent(
            violation_type=violation["violation_type"],
            source=source_name,
            evidence_url=self.evidence_storage.upload_evidence(evidence, source_name),
            confidence_score=violation["confidence"],
            timestamp=datetime.now(),
        )
        self.event_producer.publish(event)
        return event

    def get_evidence_image(self, evidence_url: str) -> tuple[bytes, str]:
        """
        Purpose:
            Return (image bytes, content type) for an evidence object name.

        Inputs:
            evidence_url:
                The evidence_url stored on the violation.

        Process:
            1. Read the image through EvidenceStorageService.

        Output:
            (image bytes, content type) for an evidence object name.
        """
        return self.evidence_storage.download_evidence(evidence_url)

    def get_jobs(self) -> list[InferenceJobResponse]:
        """
        Purpose:
            Return all jobs, newest first.

        Inputs:
            None.

        Process:
            1. Read every job through JobService.

        Output:
            All jobs, newest first.
        """
        return self.job_service.get_jobs()

    def get_job(self, job_id: int) -> InferenceJobResponse:
        """
        Purpose:
            Return one job; raises 404 when it does not exist.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Read the job through JobService (404 if unknown).

        Output:
            One job; raises 404 when it does not exist.
        """
        return self.job_service.get_job(job_id)
