import io
import json
import logging
import os
import random
import re
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

import cv2
import dotenv
import httpx
import numpy as np
import supervision as sv
import tritonclient.http as httpclient
from confluent_kafka import Producer
from fastapi import BackgroundTasks, HTTPException, UploadFile
from minio import Minio
from minio.error import S3Error
from tritonclient.utils import InferenceServerException

from job_service import JobService
from schemas import InferenceSummary, ViolationEvent


dotenv.load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class Detection:
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float
    class_id: int = 0
    class_name: str = "object"


@dataclass
class TrackState:
    track_id: int
    detection: Detection
    first_seen_frame: int
    last_seen_frame: int
    frames_seen: int = 1
    missing_frames: int = 0
    helmet_positive_count: int = 0
    helmet_negative_count: int = 0
    violation_emitted: bool = False
    best_confidence: float = 0.0
    best_frame: Optional[np.ndarray] = None


@dataclass
class TritonModelConfig:
    model_name: str
    input_size: int
    confidence_threshold: float
    iou_threshold: float
    input_name: Optional[str] = None
    output_name: Optional[str] = None


class ByteTrackService:
    def __init__(
        self,
        track_activation_threshold: float,
        lost_track_buffer: int,
        minimum_matching_threshold: float,
        frame_rate: int,
        minimum_consecutive_frames: int,
    ):
        self.tracker = sv.ByteTrack(
            track_activation_threshold=track_activation_threshold,
            lost_track_buffer=lost_track_buffer,
            minimum_matching_threshold=minimum_matching_threshold,
            frame_rate=frame_rate,
            minimum_consecutive_frames=minimum_consecutive_frames,
        )
        self.track_states: dict[int, TrackState] = {}
        self.max_missing_frames = lost_track_buffer
        logger.info(
            "Initialized ByteTrack tracker: activation_threshold=%s matching_threshold=%s lost_track_buffer=%s frame_rate=%s min_consecutive_frames=%s",
            track_activation_threshold,
            minimum_matching_threshold,
            lost_track_buffer,
            frame_rate,
            minimum_consecutive_frames,
        )

    def update(self, detections: list[Detection], frame_index: int) -> list[TrackState]:
        active_track_ids: set[int] = set()
        tracked_states: list[TrackState] = []
        tracked_detections = self.tracker.update_with_detections(self._to_supervision_detections(detections))

        tracker_ids = tracked_detections.tracker_id
        if tracker_ids is None:
            logger.debug("Frame %s: ByteTrack returned no tracker ids", frame_index)
            self._mark_missing(active_track_ids)
            return tracked_states

        for xyxy, confidence, class_id, tracker_id in zip(
            tracked_detections.xyxy,
            tracked_detections.confidence,
            tracked_detections.class_id,
            tracker_ids,
        ):
            if tracker_id is None:
                continue

            track_id = int(tracker_id)
            detection = Detection(
                x1=int(xyxy[0]),
                y1=int(xyxy[1]),
                x2=int(xyxy[2]),
                y2=int(xyxy[3]),
                confidence=float(confidence) if confidence is not None else 0.0,
                class_id=int(class_id) if class_id is not None else 0,
                class_name="two_wheeler",
            )

            track = self.track_states.get(track_id)
            if track is None:
                track = TrackState(
                    track_id=track_id,
                    detection=detection,
                    first_seen_frame=frame_index,
                    last_seen_frame=frame_index,
                    best_confidence=detection.confidence,
                )
                self.track_states[track_id] = track
                logger.debug(
                    "Frame %s: created new track_id=%s bbox=(%s,%s,%s,%s) confidence=%.4f",
                    frame_index,
                    track_id,
                    detection.x1,
                    detection.y1,
                    detection.x2,
                    detection.y2,
                    detection.confidence,
                )
            else:
                track.detection = detection
                track.last_seen_frame = frame_index
                track.frames_seen += 1
                track.missing_frames = 0
                logger.debug(
                    "Frame %s: updated track_id=%s frames_seen=%s bbox=(%s,%s,%s,%s) confidence=%.4f",
                    frame_index,
                    track_id,
                    track.frames_seen,
                    detection.x1,
                    detection.y1,
                    detection.x2,
                    detection.y2,
                    detection.confidence,
                )

            active_track_ids.add(track_id)
            tracked_states.append(track)

        self._mark_missing(active_track_ids)
        logger.debug(
            "Frame %s: tracker summary detections=%s active_tracks=%s returned_tracks=%s",
            frame_index,
            len(detections),
            len(self.track_states),
            len(tracked_states),
        )
        return tracked_states

    def _to_supervision_detections(self, detections: list[Detection]) -> sv.Detections:
        if not detections:
            return sv.Detections.empty()

        return sv.Detections(
            xyxy=np.array([[d.x1, d.y1, d.x2, d.y2] for d in detections], dtype=np.float32),
            confidence=np.array([d.confidence for d in detections], dtype=np.float32),
            class_id=np.array([d.class_id for d in detections], dtype=np.int32),
        )

    def _mark_missing(self, active_track_ids: set[int]) -> None:
        stale_track_ids: list[int] = []
        for track_id, track in self.track_states.items():
            if track_id in active_track_ids:
                continue
            track.missing_frames += 1
            if track.missing_frames > self.max_missing_frames:
                stale_track_ids.append(track_id)

        for track_id in stale_track_ids:
            self.track_states.pop(track_id, None)
            logger.debug("Retired stale track_id=%s", track_id)


class TritonInferenceService:
    def __init__(self):
        self.url = os.getenv("TRITON_SERVER_URL", "localhost:8000")
        self.client = httpclient.InferenceServerClient(url=self.url)
        self.two_wheeler_config = TritonModelConfig(
            model_name=os.getenv("TRITON_TWO_WHEELER_MODEL_NAME", "two_wheeler_detector"),
            input_size=int(os.getenv("TRITON_TWO_WHEELER_MODEL_INPUT_SIZE", "640")),
            confidence_threshold=float(os.getenv("TRITON_TWO_WHEELER_CONFIDENCE", "0.4")),
            iou_threshold=float(os.getenv("TRITON_TWO_WHEELER_IOU", "0.45")),
            input_name=os.getenv("TRITON_TWO_WHEELER_INPUT_NAME"),
            output_name=os.getenv("TRITON_TWO_WHEELER_OUTPUT_NAME"),
        )
        self.helmet_config = TritonModelConfig(
            model_name=os.getenv("TRITON_HELMET_MODEL_NAME", "helmet_detector"),
            input_size=int(os.getenv("TRITON_HELMET_MODEL_INPUT_SIZE", "640")),
            confidence_threshold=float(os.getenv("TRITON_HELMET_CONFIDENCE", "0.35")),
            iou_threshold=float(os.getenv("TRITON_HELMET_IOU", "0.45")),
            input_name=os.getenv("TRITON_HELMET_INPUT_NAME"),
            output_name=os.getenv("TRITON_HELMET_OUTPUT_NAME"),
        )
        logger.info(
            "Initialized Triton client: url=%s two_wheeler_model=%s helmet_model=%s",
            self.url,
            self.two_wheeler_config.model_name,
            self.helmet_config.model_name,
        )

    def detect_two_wheelers(self, frame: np.ndarray) -> list[Detection]:
        return self._infer_detector(frame, self.two_wheeler_config, default_class_name="two_wheeler")

    def detect_helmet(self, image: np.ndarray) -> list[Detection]:
        return self._infer_detector(image, self.helmet_config, default_class_name="helmet")

    def _infer_detector(
        self,
        image: np.ndarray,
        model_config: TritonModelConfig,
        default_class_name: str,
    ) -> list[Detection]:
        logger.debug(
            "Running Triton inference: model=%s image_shape=%s input_size=%s",
            model_config.model_name,
            image.shape,
            model_config.input_size,
        )
        input_tensor, scale, pad_x, pad_y = self._preprocess_image(image, model_config.input_size)

        input_name = model_config.input_name or self._resolve_input_name(model_config.model_name)
        infer_input = httpclient.InferInput(input_name, input_tensor.shape, "FP32")
        infer_input.set_data_from_numpy(input_tensor)

        try:
            result = self.client.infer(model_name=model_config.model_name, inputs=[infer_input])
        except InferenceServerException as exc:
            raise HTTPException(status_code=502, detail=f"Triton inference failed: {exc}") from exc

        output_name = model_config.output_name or result.get_response()["outputs"][0]["name"]
        raw_output = result.as_numpy(output_name)
        detections = self._parse_detections(
            raw_output=raw_output,
            image_shape=image.shape,
            scale=scale,
            pad_x=pad_x,
            pad_y=pad_y,
            confidence_threshold=model_config.confidence_threshold,
            iou_threshold=model_config.iou_threshold,
            default_class_name=default_class_name,
        )
        logger.debug(
            "Triton inference complete: model=%s detections=%s",
            model_config.model_name,
            len(detections),
        )
        return detections

    def _resolve_input_name(self, model_name: str) -> str:
        metadata = self.client.get_model_metadata(model_name=model_name)
        return metadata["inputs"][0]["name"]

    def _preprocess_image(self, image: np.ndarray, input_size: int) -> tuple[np.ndarray, float, float, float]:
        image_height, image_width = image.shape[:2]
        scale = min(input_size / image_width, input_size / image_height)
        resized_width = int(round(image_width * scale))
        resized_height = int(round(image_height * scale))
        resized = cv2.resize(image, (resized_width, resized_height))

        canvas = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
        pad_x = (input_size - resized_width) / 2
        pad_y = (input_size - resized_height) / 2
        top = int(round(pad_y - 0.1))
        left = int(round(pad_x - 0.1))
        canvas[top:top + resized_height, left:left + resized_width] = resized

        tensor = canvas[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        tensor = np.expand_dims(tensor, axis=0)
        return tensor, scale, pad_x, pad_y

    def _parse_detections(
        self,
        raw_output: np.ndarray,
        image_shape: tuple[int, ...],
        scale: float,
        pad_x: float,
        pad_y: float,
        confidence_threshold: float,
        iou_threshold: float,
        default_class_name: str,
    ) -> list[Detection]:
        predictions = np.squeeze(raw_output)
        if predictions.ndim == 1:
            predictions = np.expand_dims(predictions, axis=0)

        if predictions.ndim == 2 and predictions.shape[0] < predictions.shape[1] and predictions.shape[0] <= 128:
            predictions = predictions.T

        detections: list[Detection] = []
        for prediction in predictions:
            parsed = self._prediction_to_detection(
                prediction=prediction,
                image_shape=image_shape,
                scale=scale,
                pad_x=pad_x,
                pad_y=pad_y,
                confidence_threshold=confidence_threshold,
                default_class_name=default_class_name,
            )
            if parsed is not None:
                detections.append(parsed)

        return self._non_max_suppression(detections, iou_threshold)

    def _prediction_to_detection(
        self,
        prediction: np.ndarray,
        image_shape: tuple[int, ...],
        scale: float,
        pad_x: float,
        pad_y: float,
        confidence_threshold: float,
        default_class_name: str,
    ) -> Optional[Detection]:
        if len(prediction) < 5:
            return None

        if len(prediction) in (6, 7):
            x1, y1, x2, y2 = prediction[:4]
            confidence = float(prediction[4])
            class_id = int(prediction[5]) if len(prediction) > 5 else 0
        else:
            x_center, y_center, width, height = prediction[:4]
            if len(prediction) > 6 and 0.0 <= prediction[4] <= 1.0:
                objectness = float(prediction[4])
                class_scores = prediction[5:]
                if len(class_scores) == 0:
                    return None
                class_id = int(np.argmax(class_scores))
                confidence = objectness * float(class_scores[class_id])
            else:
                class_scores = prediction[4:]
                if len(class_scores) == 0:
                    return None
                class_id = int(np.argmax(class_scores))
                confidence = float(class_scores[class_id])

            if confidence < confidence_threshold:
                return None
            x1 = x_center - (width / 2)
            y1 = y_center - (height / 2)
            x2 = x_center + (width / 2)
            y2 = y_center + (height / 2)

        if confidence < confidence_threshold:
            return None

        x1 = (x1 - pad_x) / scale
        y1 = (y1 - pad_y) / scale
        x2 = (x2 - pad_x) / scale
        y2 = (y2 - pad_y) / scale

        image_height, image_width = image_shape[:2]
        x1 = int(np.clip(x1, 0, image_width - 1))
        y1 = int(np.clip(y1, 0, image_height - 1))
        x2 = int(np.clip(x2, 0, image_width - 1))
        y2 = int(np.clip(y2, 0, image_height - 1))

        if x2 <= x1 or y2 <= y1:
            return None

        return Detection(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            confidence=confidence,
            class_id=class_id,
            class_name=default_class_name if class_id == 0 else f"{default_class_name}_{class_id}",
        )

    def _non_max_suppression(self, detections: list[Detection], iou_threshold: float) -> list[Detection]:
        detections = sorted(detections, key=lambda detection: detection.confidence, reverse=True)
        kept: list[Detection] = []
        while detections:
            candidate = detections.pop(0)
            kept.append(candidate)
            detections = [
                detection
                for detection in detections
                if self._iou(candidate, detection) < iou_threshold
            ]
        return kept

    def _iou(self, first: Detection, second: Detection) -> float:
        x1 = max(first.x1, second.x1)
        y1 = max(first.y1, second.y1)
        x2 = min(first.x2, second.x2)
        y2 = min(first.y2, second.y2)

        intersection = max(0, x2 - x1) * max(0, y2 - y1)
        if intersection == 0:
            return 0.0

        first_area = (first.x2 - first.x1) * (first.y2 - first.y1)
        second_area = (second.x2 - second.x1) * (second.y2 - second.y1)
        union = first_area + second_area - intersection
        return intersection / union if union else 0.0


class EvidenceStorageService:
    def __init__(self):
        self.endpoint = os.getenv("MINIO_ENDPOINT", "localhost:9000")
        self.public_endpoint = os.getenv("MINIO_PUBLIC_ENDPOINT", self.endpoint)
        self.bucket_name = os.getenv("MINIO_BUCKET_NAME", "traffic-data")
        self.client = Minio(
            self.endpoint,
            access_key=os.getenv("MINIO_ACCESS_KEY", "admin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "password123"),
            secure=os.getenv("MINIO_SECURE", "false").lower() == "true",
        )
        self._ensure_bucket_exists()
        logger.info(
            "Initialized evidence storage: endpoint=%s bucket=%s secure=%s",
            self.endpoint,
            self.bucket_name,
            os.getenv("MINIO_SECURE", "false").lower() == "true",
        )

    def upload_evidence(self, frame: np.ndarray, source_name: str) -> str:
        object_name = self._build_object_name(source_name)
        success, encoded = cv2.imencode(".jpg", frame)
        if not success:
            raise HTTPException(status_code=500, detail="Unable to encode evidence frame")

        content = encoded.tobytes()
        self.client.put_object(
            bucket_name=self.bucket_name,
            object_name=object_name,
            data=io.BytesIO(content),
            length=len(content),
            content_type="image/jpeg",
        )
        protocol = "https" if os.getenv("MINIO_SECURE", "false").lower() == "true" else "http"
        evidence_url = f"{protocol}://{self.public_endpoint}/{self.bucket_name}/{object_name}"
        logger.info("Uploaded evidence: source=%s object_name=%s", source_name, object_name)
        return evidence_url

    def download_evidence(self, evidence_reference: str) -> tuple[bytes, str]:
        object_name = self._resolve_object_name(evidence_reference)
        logger.info("Downloading evidence: reference=%s object_name=%s", evidence_reference, object_name)
        try:
            response = self.client.get_object(
                bucket_name=self.bucket_name,
                object_name=object_name,
            )
            content = response.read()
            content_type = response.headers.get("Content-Type", "image/jpeg")
            logger.info(
                "Downloaded evidence: object_name=%s bytes=%s content_type=%s",
                object_name,
                len(content),
                content_type,
            )
            return content, content_type
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}:
                raise HTTPException(status_code=404, detail="Evidence image not found") from exc
            raise HTTPException(status_code=500, detail=f"Unable to download evidence image: {exc}") from exc
        finally:
            if "response" in locals():
                response.close()
                response.release_conn()

    def _ensure_bucket_exists(self) -> None:
        try:
            if not self.client.bucket_exists(self.bucket_name):
                self.client.make_bucket(self.bucket_name)
                logger.info("Created MinIO bucket: %s", self.bucket_name)
        except S3Error as exc:
            raise HTTPException(status_code=500, detail=f"MinIO bucket setup failed: {exc}") from exc

    def _build_object_name(self, source_name: str) -> str:
        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S%f")
        cleaned_source = os.path.splitext(os.path.basename(source_name))[0] or "camera"
        return f"violations/{cleaned_source}/{timestamp}_{uuid.uuid4().hex}.jpg"

    def _resolve_object_name(self, evidence_reference: str) -> str:
        if not evidence_reference:
            raise HTTPException(status_code=400, detail="Evidence reference is required")

        parsed = urlparse(evidence_reference)
        if not parsed.scheme or not parsed.netloc:
            return evidence_reference.lstrip("/")

        object_path = parsed.path.lstrip("/")
        bucket_prefix = f"{self.bucket_name}/"
        if object_path.startswith(bucket_prefix):
            return object_path[len(bucket_prefix):]
        return object_path


class ViolationEventProducer:
    def __init__(self):
        self.topic = os.getenv("VIOLATION_TOPIC", "violation_events")
        self.producer = Producer(
            {
                "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
            }
        )
        logger.info(
            "Initialized Kafka producer: bootstrap_servers=%s topic=%s",
            os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
            self.topic,
        )

    def publish(self, violation_event: ViolationEvent) -> None:
        payload = json.dumps(
            violation_event.model_dump(mode="json"),
            default=str,
        ).encode("utf-8")
        self.producer.produce(self.topic, payload)
        self.producer.flush()
        logger.info(
            "Published violation event: topic=%s vehicle_number=%s source=%s confidence=%s",
            self.topic,
            violation_event.vehicle_number,
            violation_event.source,
            violation_event.confidence_score,
        )


class VehicleServiceClient:
    def __init__(self):
        vehicle_service_port = os.getenv("VEHICLE_SERVICE_PORT", "8002")
        if os.getenv("ENVIRONMENT") == "local":
            self.base_url = f"http://localhost:{vehicle_service_port}/vehicle_service"
        else:
            self.base_url = f"http://vehicle_service:{vehicle_service_port}/vehicle_service"
        logger.info("Initialized vehicle service client: base_url=%s", self.base_url)

    def get_vehicle_numbers(self) -> list[str]:
        try:
            response = httpx.get(f"{self.base_url}/vehicles", timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Vehicle service request failed: {exc}") from exc

        vehicles = response.json()
        return [vehicle["vehicle_number"] for vehicle in vehicles]


class InferenceService:
    def __init__(self):
        self.triton_service = TritonInferenceService()
        self.evidence_storage = EvidenceStorageService()
        self.event_producer = ViolationEventProducer()
        self.vehicle_service_client = VehicleServiceClient()
        self.job_service = JobService()
        self.default_frame_stride = int(os.getenv("INFERENCE_FRAME_STRIDE", "5"))
        self.tracker_activation_threshold = float(os.getenv("TRACKER_ACTIVATION_THRESHOLD", "0.25"))
        self.tracker_matching_threshold = float(os.getenv("TRACKER_MATCHING_THRESHOLD", "0.8"))
        self.tracker_max_missing_frames = int(os.getenv("TRACKER_MAX_MISSING_FRAMES", "30"))
        self.tracker_frame_rate = int(os.getenv("TRACKER_FRAME_RATE", "30"))
        self.tracker_min_consecutive_frames = int(os.getenv("TRACKER_MIN_CONSECUTIVE_FRAMES", "1"))
        self.min_violation_frames = int(os.getenv("TRACKER_MIN_VIOLATION_FRAMES", "3"))
        self.min_track_frames = int(os.getenv("TRACKER_MIN_TRACK_FRAMES", "2"))
        self.output_dir = os.getenv(
            "INFERENCE_OUTPUT_DIR",
            os.path.join(os.path.dirname(__file__), "outputs"),
        )
        self.demo_violations_by_source_frame = self._load_demo_violations_from_metadata()
        self.use_demo_violations = bool(self.demo_violations_by_source_frame)
        logger.info(
            "Initialized inference service: frame_stride=%s min_track_frames=%s min_violation_frames=%s output_dir=%s",
            self.default_frame_stride,
            self.min_track_frames,
            self.min_violation_frames,
            self.output_dir,
        )
        logger.info(
            "Demo violations mode: enabled=%s mapped_entries=%s",
            self.use_demo_violations,
            sum(len(items) for items in self.demo_violations_by_source_frame.values()),
        )

    async def create_video_job(
        self,
        upload_file: UploadFile,
        background_tasks: BackgroundTasks,
        frame_stride: Optional[int] = None,
        max_frames: Optional[int] = None,
        save_output: bool = False,
    ):
        stride = max(1, frame_stride or self.default_frame_stride)
        suffix = os.path.splitext(upload_file.filename or "video.mp4")[1] or ".mp4"
        logger.info(
            "Received video job request: filename=%s frame_stride=%s max_frames=%s save_output=%s",
            upload_file.filename,
            stride,
            max_frames,
            save_output,
        )
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(await upload_file.read())
            temp_path = temp_file.name

        try:
            source_name = upload_file.filename or os.path.basename(temp_path)
            job = self.job_service.create_job(
                source_filename=source_name,
                frame_stride=stride,
                max_frames=max_frames,
                save_output=save_output,
            )
            background_tasks.add_task(
                self._run_video_job,
                job.job_id,
                temp_path,
                source_name,
                stride,
                max_frames,
                save_output,
            )
            logger.info("Queued inference job: job_id=%s source=%s", job.job_id, source_name)
            return job
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
                logger.info("Removed temporary video file after job creation failure")
            raise
        finally:
            await upload_file.close()

    def _run_video_job(
        self,
        job_id: int,
        temp_path: str,
        source_name: str,
        frame_stride: int,
        max_frames: Optional[int],
        save_output: bool,
    ) -> None:
        logger.info(
            "Starting background inference job: job_id=%s source=%s save_output=%s",
            job_id,
            source_name,
            save_output,
        )
        self.job_service.mark_running(job_id)
        try:
            summary = self._process_video_capture(
                capture=cv2.VideoCapture(temp_path),
                source_name=source_name,
                frame_stride=frame_stride,
                max_frames=max_frames,
                save_output=save_output,
            )
            self.job_service.mark_completed(job_id, summary.model_dump(mode="json"))
            logger.info(
                "Completed background inference job: job_id=%s processed_frames=%s total_detections=%s violations=%s",
                job_id,
                summary.processed_frames,
                summary.total_detections,
                len(summary.violations),
            )
        except Exception as exc:
            logger.exception("Inference job failed: job_id=%s source=%s", job_id, source_name)
            self.job_service.mark_failed(job_id, str(exc))
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)
                logger.info("Removed temporary video file for job_id=%s", job_id)

    def get_evidence_image(self, evidence_reference: str) -> tuple[bytes, str]:
        logger.info("Fetching evidence image through inference service: reference=%s", evidence_reference)
        return self.evidence_storage.download_evidence(evidence_reference)

    def get_jobs(self):
        return self.job_service.get_jobs()

    def get_job(self, job_id: int):
        return self.job_service.get_job(job_id)

    def _process_video_capture(
        self,
        capture: cv2.VideoCapture,
        source_name: str,
        frame_stride: Optional[int],
        max_frames: Optional[int],
        save_output: bool,
    ) -> InferenceSummary:
        stride = max(1, frame_stride or self.default_frame_stride)
        if not capture.isOpened():
            raise HTTPException(status_code=400, detail=f"Unable to open source: {source_name}")
        logger.info(
            "Starting video capture processing: source=%s stride=%s max_frames=%s save_output=%s",
            source_name,
            stride,
            max_frames,
            save_output,
        )

        processed_frames = 0
        total_detections = 0
        violations: list[ViolationEvent] = []
        frame_index = 0
        output_video_path: str | None = None
        output_writer: cv2.VideoWriter | None = None
        tracker = ByteTrackService(
            track_activation_threshold=self.tracker_activation_threshold,
            lost_track_buffer=self.tracker_max_missing_frames,
            minimum_matching_threshold=self.tracker_matching_threshold,
            frame_rate=self.tracker_frame_rate,
            minimum_consecutive_frames=self.tracker_min_consecutive_frames,
        )

        try:
            if save_output:
                output_video_path, output_writer = self._create_output_writer(capture, source_name)
            while True:
                success, frame = capture.read()
                if not success:
                    break

                current_frame_number = frame_index + 1
                if self.use_demo_violations:
                    demo_frame_violations = self._build_demo_violations(
                        source_name=source_name,
                        frame_index=current_frame_number,
                    )
                    for violation_event in demo_frame_violations:
                        self.event_producer.publish(violation_event)
                    violations.extend(demo_frame_violations)

                if frame_index % stride != 0:
                    if output_writer is not None:
                        output_writer.write(frame)
                    frame_index += 1
                    continue

                frame_index += 1
                processed_frames += 1
                frame_violations, frame_detections, annotated_frame = self._process_frame(
                    frame=frame,
                    source_name=source_name,
                    frame_index=frame_index,
                    tracker=tracker,
                )
                violations.extend(frame_violations)
                total_detections += frame_detections
                if output_writer is not None:
                    output_writer.write(annotated_frame)
                logger.debug(
                    "Processed frame: source=%s frame_index=%s processed_frames=%s detections=%s violations=%s",
                    source_name,
                    frame_index,
                    processed_frames,
                    frame_detections,
                    len(frame_violations),
                )

                if max_frames is not None and processed_frames >= max_frames:
                    break
        finally:
            capture.release()
            if output_writer is not None:
                output_writer.release()
                logger.info("Released output video writer: path=%s", output_video_path)
            logger.info("Released video capture: source=%s", source_name)

        return InferenceSummary(
            source=source_name,
            processed_frames=processed_frames,
            total_detections=total_detections,
            violations=violations,
            output_video_path=output_video_path,
        )

    def _process_frame(
        self,
        frame: np.ndarray,
        source_name: str,
        frame_index: int,
        tracker: ByteTrackService,
    ) -> tuple[list[ViolationEvent], int, np.ndarray]:
        frame_violations: list[ViolationEvent] = []
        annotated_frame = frame.copy()
        two_wheeler_detections = self.triton_service.detect_two_wheelers(frame)
        tracked_states = tracker.update(two_wheeler_detections, frame_index)
        logger.debug(
            "Frame analysis: source=%s frame_index=%s raw_detections=%s tracked_states=%s",
            source_name,
            frame_index,
            len(two_wheeler_detections),
            len(tracked_states),
        )

        for track in tracked_states:
            detection = track.detection
            cv2.rectangle(
                annotated_frame,
                (detection.x1, detection.y1),
                (detection.x2, detection.y2),
                (0, 255, 0),
                2,
            )
            cv2.putText(
                annotated_frame,
                f"two_wheeler id:{track.track_id} conf:{detection.confidence:.2f}",
                (detection.x1, max(20, detection.y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 255, 0),
                2,
            )

            cropped = frame[detection.y1:detection.y2, detection.x1:detection.x2]
            if cropped.size == 0:
                continue

            helmet_detections = self.triton_service.detect_helmet(cropped)
            if helmet_detections:
                track.helmet_positive_count += 1
                logger.debug(
                    "Helmet detected: source=%s frame_index=%s track_id=%s positive_count=%s",
                    source_name,
                    frame_index,
                    track.track_id,
                    track.helmet_positive_count,
                )
                for helmet_detection in helmet_detections:
                    helmet_x1 = detection.x1 + helmet_detection.x1
                    helmet_y1 = detection.y1 + helmet_detection.y1
                    helmet_x2 = detection.x1 + helmet_detection.x2
                    helmet_y2 = detection.y1 + helmet_detection.y2
                    cv2.rectangle(
                        annotated_frame,
                        (helmet_x1, helmet_y1),
                        (helmet_x2, helmet_y2),
                        (255, 0, 0),
                        2,
                    )
                    cv2.putText(
                        annotated_frame,
                        f"helmet id:{track.track_id} conf:{helmet_detection.confidence:.2f}",
                        (helmet_x1, max(20, helmet_y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (255, 0, 0),
                        2,
                )
                cv2.putText(
                    annotated_frame,
                    f"helmet track:{track.track_id}",
                    (detection.x1, min(frame.shape[0] - 10, detection.y2 + 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 0, 0),
                    2,
                )
                continue

            track.helmet_negative_count += 1
            logger.debug(
                "No helmet detected: source=%s frame_index=%s track_id=%s negative_count=%s",
                source_name,
                frame_index,
                track.track_id,
                track.helmet_negative_count,
            )
            cv2.putText(
                annotated_frame,
                f"no_helmet id:{track.track_id} conf:{detection.confidence:.2f}",
                (detection.x1, min(frame.shape[0] - 10, detection.y2 + 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 0, 255),
                2,
            )

            if detection.confidence >= track.best_confidence:
                track.best_confidence = detection.confidence
                track.best_frame = annotated_frame.copy()

            if not self._should_emit_violation(track):
                continue

            if self.use_demo_violations:
                # Demo mode keeps detection/tracking visuals, but violation events come from metadata.
                continue

            evidence_frame = track.best_frame if track.best_frame is not None else annotated_frame
            evidence_url = self.evidence_storage.upload_evidence(evidence_frame, source_name)
            violation_event = ViolationEvent(
                vehicle_number=self._get_vehicle_number_for_violation(),
                violation_type="no_helmet",
                source=os.path.basename(source_name),
                evidence_url=evidence_url,
                confidence_score=round(track.best_confidence or detection.confidence, 4),
                timestamp=datetime.now(),
            )
            self.event_producer.publish(violation_event)
            track.violation_emitted = True
            frame_violations.append(violation_event)
            logger.info(
                "Violation emitted: source=%s frame_index=%s track_id=%s evidence_url=%s",
                source_name,
                frame_index,
                track.track_id,
                evidence_url,
            )

        return frame_violations, len(two_wheeler_detections), annotated_frame

    def _create_output_writer(
        self,
        capture: cv2.VideoCapture,
        source_name: str,
    ) -> tuple[str, cv2.VideoWriter]:
        os.makedirs(self.output_dir, exist_ok=True)
        source_stem = os.path.splitext(os.path.basename(source_name))[0] or "video"
        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
        output_video_path = os.path.join(
            self.output_dir,
            f"{source_stem}_{timestamp}_{uuid.uuid4().hex[:8]}.mp4",
        )
        frame_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
        frame_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 0:
            fps = 20.0
        writer = cv2.VideoWriter(
            output_video_path,
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (frame_width, frame_height),
        )
        if not writer.isOpened():
            raise HTTPException(status_code=500, detail="Unable to create output video writer")
        logger.info(
            "Created output video writer: path=%s fps=%s size=%sx%s",
            output_video_path,
            fps,
            frame_width,
            frame_height,
        )
        return output_video_path, writer

    def _should_emit_violation(self, track: TrackState) -> bool:
        if track.violation_emitted:
            return False
        if track.frames_seen < self.min_track_frames:
            return False
        if track.helmet_positive_count > 0:
            return False
        return track.helmet_negative_count >= self.min_violation_frames

    def _get_vehicle_number_for_violation(self) -> str:
        vehicle_numbers = self.vehicle_service_client.get_vehicle_numbers()
        if not vehicle_numbers:
            raise HTTPException(status_code=500, detail="No vehicles available in vehicle service")
        return random.choice(vehicle_numbers)

    def _load_demo_violations_from_metadata(self) -> dict[tuple[str, int], list[dict]]:
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        metadata_path = os.path.join(repo_root, "data", "violations", "violations_metadata.json")

        if not os.path.exists(metadata_path):
            logger.info("Demo violations metadata not found at: %s", metadata_path)
            return {}

        try:
            with open(metadata_path, "r", encoding="utf-8") as file_obj:
                metadata_items = json.load(file_obj)
        except (OSError, json.JSONDecodeError):
            logger.exception("Failed to load demo violations metadata from: %s", metadata_path)
            return {}

        if not isinstance(metadata_items, list):
            logger.warning("Demo violations metadata is not a list: %s", metadata_path)
            return {}

        mapped: dict[tuple[str, int], list[dict]] = {}
        for item in metadata_items:
            if not isinstance(item, dict):
                continue

            image_name = str(item.get("image_name", "")).strip()
            source_from_image, frame_number = self._extract_source_and_frame_from_image_name(image_name)
            if frame_number is None:
                continue

            source_value = str(item.get("source", "")).strip() or source_from_image
            if not source_value:
                continue

            key = (self._normalize_source_name(source_value), frame_number)
            mapped.setdefault(key, []).append(item)

        return mapped

    def _extract_source_and_frame_from_image_name(self, image_name: str) -> tuple[str, Optional[int]]:
        match = re.match(r"^(video\d+)_([0-9]+)\.[A-Za-z0-9]+$", image_name)
        if not match:
            return "", None

        source = match.group(1)
        try:
            frame_number = int(match.group(2))
        except ValueError:
            return source, None
        return source, frame_number

    def _normalize_source_name(self, source_name: str) -> str:
        return os.path.splitext(os.path.basename(source_name.strip()))[0].lower()

    def _build_demo_violations(self, source_name: str, frame_index: int) -> list[ViolationEvent]:
        key = (self._normalize_source_name(source_name), frame_index)
        matched_items = self.demo_violations_by_source_frame.get(key, [])
        violation_events: list[ViolationEvent] = []

        for item in matched_items:
            timestamp_value = item.get("timestamp")
            timestamp = self._parse_demo_timestamp(timestamp_value)
            evidence_url = item.get("evidence_url") or item.get("evidance_url") or ""
            vehicle_number = self._resolve_demo_vehicle_number(item)
            violation_events.append(
                ViolationEvent(
                    vehicle_number=vehicle_number,
                    violation_type=str(item.get("violation_type", "no_helmet")),
                    source=str(item.get("source", self._normalize_source_name(source_name))),
                    evidence_url=str(evidence_url),
                    confidence_score=float(item.get("confidence_score", 0.0) or 0.0),
                    timestamp=timestamp,
                )
            )

        if violation_events:
            logger.info(
                "Demo violation match: source=%s frame_index=%s matched_events=%s",
                source_name,
                frame_index,
                len(violation_events),
            )

        return violation_events

    def _resolve_demo_vehicle_number(self, item: dict) -> str:
        # Always source vehicle number from the vehicle service (backed by vehicle table).
        return self._get_vehicle_number_for_violation()

    def _parse_demo_timestamp(self, raw_timestamp) -> datetime:
        if isinstance(raw_timestamp, datetime):
            return raw_timestamp

        if raw_timestamp is None:
            return datetime.now()

        raw_text = str(raw_timestamp).strip()
        if not raw_text:
            return datetime.now()

        try:
            return datetime.fromisoformat(raw_text.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now()
