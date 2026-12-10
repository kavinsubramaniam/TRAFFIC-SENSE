"""
MODULE: evidence_storage.py

Purpose:
    Store and serve violation evidence images in MinIO.

    Evidence is served only through the authenticated /evidence route (the
    bucket is private), and only objects under EVIDENCE_PREFIX can be read: the
    route can never be used to download other files from the bucket (videos,
    datasets, ...).

Responsibilities:
    - Upload evidence crops and read them back (EvidenceStorageService).
"""

import io
import logging
import os
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

import cv2
import numpy as np
from fastapi import HTTPException
from minio import Minio
from minio.error import S3Error

logger = logging.getLogger(__name__)

EVIDENCE_PREFIX = "violations/"  # the only folder the /evidence route may read
JPEG_QUALITY = 95  # high: the verifier must read the number plate


class EvidenceStorageService:
    """
    Purpose:
        Upload evidence crops and read them back.

        The MinIO client connects on first use; ensure_bucket() runs once at
        application startup.

    Attributes:
        endpoint:
            MinIO address the service uses (container name in Docker).

        public_endpoint:
            Address written into evidence URLs (localhost:9000).

        bucket_name:
            The bucket shared with the ML pipelines.

        secure:
            Use HTTPS to reach MinIO.

        client:
            The MinIO client (injectable for tests).

    Main operations:
        - ensure_bucket(): create the bucket if it does not exist yet.
        - upload_evidence(): encode one evidence image as JPEG and store it.
        - download_evidence(): read one evidence image.
        - build_object_name(): return a new object name: violations/<video
          name>/<timestamp>_<random>.jpg.
        - resolve_object_name(): turn an evidence URL (or bare object name) into
          a safe object name.

    Lifecycle:
        Created once inside the shared InferenceService and kept for the life
        of the process. The MinIO client opens connections on demand and pools
        them.
    """

    def __init__(self, client: Minio | None = None):
        """
        Purpose:
            Read the MinIO settings and build the client.

        Inputs:
            client:
                A MinIO client to use instead (tests pass a dummy).

        Process:
            1. Read the endpoint, public endpoint, bucket and HTTPS setting
               from the environment.
            2. Use the given client, or create one with MINIO_ACCESS_KEY and
               MINIO_SECRET_KEY.

        Output:
            None.
        """
        self.endpoint = os.getenv("MINIO_ENDPOINT", "localhost:9000")
        self.public_endpoint = os.getenv("MINIO_PUBLIC_ENDPOINT", self.endpoint)
        self.bucket_name = os.getenv("MINIO_BUCKET_NAME", "traffic-data")
        self.secure = os.getenv("MINIO_SECURE", "false").lower() == "true"
        self.client = client or Minio(
            self.endpoint,
            access_key=os.getenv("MINIO_ACCESS_KEY"),
            secret_key=os.getenv("MINIO_SECRET_KEY"),
            secure=self.secure,
        )

    def ensure_bucket(self) -> None:
        """
        Purpose:
            Create the bucket if it does not exist yet.

        Inputs:
            None.

        Process:
            1. Check whether the bucket exists.
            2. Create it if not, and log that.

        Output:
            None.
        """
        if not self.client.bucket_exists(self.bucket_name):
            self.client.make_bucket(self.bucket_name)
            logger.info("Created MinIO bucket %s", self.bucket_name)

    def upload_evidence(self, frame: np.ndarray, source_name: str) -> str:
        """
        Purpose:
            Encode one evidence image as JPEG and store it.

        Inputs:
            frame:
                The evidence crop (BGR image from OpenCV).

            source_name:
                The uploaded video's file name (groups objects per video).

        Process:
            1. Encode the image as JPEG at JPEG_QUALITY (raise if encoding
               fails).
            2. Build a unique object name under violations/<video>/.
            3. Upload it with content type image/jpeg.
            4. Return its URL on the public endpoint.

        Output:
            The evidence URL saved with the violation. It identifies the object;
            browsers fetch the image through /inference_service/evidence, never
            from MinIO directly.

            Errors:
                RuntimeError: When the image cannot be encoded.
        """
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            raise RuntimeError("Unable to encode evidence image")
        content = encoded.tobytes()
        object_name = self.build_object_name(source_name)
        self.client.put_object(self.bucket_name, object_name, io.BytesIO(content), len(content),
                               content_type="image/jpeg")
        protocol = "https" if self.secure else "http"
        return f"{protocol}://{self.public_endpoint}/{self.bucket_name}/{object_name}"

    def download_evidence(self, evidence_url: str) -> tuple[bytes, str]:
        """
        Purpose:
            Read one evidence image.

        Inputs:
            evidence_url:
                The URL or object name stored on the violation.

        Process:
            1. Turn the URL into a safe object name (404 if it is not
               evidence).
            2. Read the object and its content type; a missing object becomes
               404.
            3. Close the response and return its connection to the pool.

        Output:
            (image bytes, content type).

            Errors:
                HTTPException: 404 when it is not an evidence object or does not exist.
        """
        object_name = self.resolve_object_name(evidence_url)
        response = None
        try:
            response = self.client.get_object(self.bucket_name, object_name)
            return response.read(), response.headers.get("Content-Type", "image/jpeg")
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}:
                raise HTTPException(status_code=404, detail="Evidence not found") from exc
            raise
        finally:
            # Return the HTTP connection to the MinIO client's pool.
            if response is not None:
                response.close()
                response.release_conn()

    @staticmethod
    def build_object_name(source_name: str) -> str:
        """
        Purpose:
            Return a new object name: violations/<video name>/<timestamp>_<random>.jpg.

            The random part keeps names unique even for two violations in the same
            microsecond, and the challan service relies on that (evidence_url
            is unique).

        Inputs:
            source_name:
                The uploaded video's file name.

        Process:
            1. Take a UTC timestamp with microseconds.
            2. Use the video's file name without extension as the folder
               ("camera" if empty).
            3. Join them with a random hex suffix under violations/.

        Output:
            A new object name: violations/<video
            name>/<timestamp>_<random>.jpg.
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        video = os.path.splitext(os.path.basename(source_name))[0] or "camera"
        return f"{EVIDENCE_PREFIX}{video}/{timestamp}_{uuid.uuid4().hex}.jpg"

    def resolve_object_name(self, evidence_url: str) -> str:
        """
        Purpose:
            Turn an evidence URL (or bare object name) into a safe object name.

            Accepts "http://host/<bucket>/violations/..." or "violations/...".

        Inputs:
            evidence_url:
                The value sent by the client.

        Process:
            1. Take the URL's path (or the value itself when it is not a URL)
               and drop the leading slash.
            2. Remove the bucket name prefix if present.
            3. Raise 404 unless the result is under violations/ and has no ".."
               segment.

        Output:
            An object name under EVIDENCE_PREFIX.

            Errors:
                HTTPException: 404 for anything outside the evidence prefix or
                    containing "..", so no other object can be read.
        """
        path = urlparse(evidence_url).path if "://" in evidence_url else evidence_url
        path = path.lstrip("/")
        bucket_prefix = f"{self.bucket_name}/"
        if path.startswith(bucket_prefix):
            path = path[len(bucket_prefix):]
        if not path.startswith(EVIDENCE_PREFIX) or ".." in path.split("/"):
            raise HTTPException(status_code=404, detail="Evidence not found")
        return path
