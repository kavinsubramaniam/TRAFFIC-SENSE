"""
MODULE: conftest.py

Purpose:
    Inference service test setup: test JWT settings and in-memory fakes.

    No database, MinIO, Kafka or GPU is needed. The environment variables are set
    before app is imported, because database.py reads them at import time.

Responsibilities:
    - Set test JWT settings before the app is imported and make the rule module
      importable.
    - Provide in-memory fakes for jobs, MinIO and Kafka (FakeJobDAO,
      FakeStorage, FakeProducer).
    - Provide the wired service, a test client and a login helper (fakes,
      client, login, make_token).
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.update({
    "INFERENCE_SERVICE_DB_URL": "postgresql://test:test@localhost:5432/test",
    "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
    "JWT_ISSUER": "trafficsense-user-service",
    "JWT_AUDIENCE": "trafficsense-api-gateway",
})

# Make the DeepStream-free rule module importable for its tests.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline" / "deepstream" / "src"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402

from app import app  # noqa: E402
from routes import get_inference_service  # noqa: E402
from services import InferenceService  # noqa: E402
from services.job_service import JobService  # noqa: E402


def make_token(role="admin", user_id="1", minutes=60) -> str:
    """
    Purpose:
        Sign a test JWT the way the user service does.

    Inputs:
        role:
            The role claim.

        user_id:
            The user_id claim.

        minutes:
            Lifetime; a negative value gives an expired token.

    Process:
        1. Build the claims: user_id, role, issuer, audience and expiry.
        2. Sign them with the test secret using HS256.

    Output:
        The signed JWT.
    """
    return jwt.encode({
        "user_id": user_id, "role": role,
        "iss": os.environ["JWT_ISSUER"], "aud": os.environ["JWT_AUDIENCE"],
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes),
    }, os.environ["SECRET_KEY"], algorithm="HS256")


class FakeJobDAO:
    """
    Purpose:
        In-memory stand-in for InferenceJobDAO (same method names).

    Attributes:
        jobs:
            Stored jobs by ID.

    Main operations:
        - create_job(): store a queued job and return it.
        - get_job(): return the job with this ID, or None.
        - get_jobs(): return every job.
        - mark_running(): set the job to running.
        - mark_completed(): set the job to completed with its result.
        - mark_failed(): set the job to failed with its error message.

    Lifecycle:
        Created fresh for each test by the fakes fixture; tests read its jobs
        dict to check status changes.
    """
    def __init__(self):
        """
        Purpose:
            Start with no jobs.

        Inputs:
            None.

        Process:
            1. Create an empty jobs dict (by ID).

        Output:
            None.
        """
        self.jobs: dict[int, SimpleNamespace] = {}

    def create_job(self, source_filename, frame_stride, save_output):
        """
        Purpose:
            Store a queued job and return it.

        Inputs:
            source_filename:
                The client's file name.

            frame_stride:
                Detector runs on every Nth frame.

            save_output:
                Keep the annotated video after the job.

        Process:
            1. Store a queued job with the next ID and a creation time.
            2. Return it.

        Output:
            The new job.
        """
        job = SimpleNamespace(job_id=len(self.jobs) + 1, status="queued", source_filename=source_filename,
                              frame_stride=frame_stride, save_output=save_output, result=None,
                              error_message=None, created_at=datetime.now(timezone.utc),
                              started_at=None, completed_at=None)
        self.jobs[job.job_id] = job
        return job

    def get_job(self, job_id):
        """
        Purpose:
            Return the job with this ID, or None.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Return the stored job, or None.

        Output:
            The job with this ID, or None.
        """
        return self.jobs.get(job_id)

    def get_jobs(self):
        """
        Purpose:
            Return every job.

        Inputs:
            None.

        Process:
            1. Return every stored job.

        Output:
            Every job.
        """
        return list(self.jobs.values())[::-1]

    def mark_running(self, job_id):
        """
        Purpose:
            Set the job to running.

        Inputs:
            job_id:
                The job's primary key.

        Process:
            1. Set the job's status to running.

        Output:
            None.
        """
        self.jobs[job_id].status = "running"

    def mark_completed(self, job_id, result):
        """
        Purpose:
            Set the job to completed with its result.

        Inputs:
            job_id:
                The job's primary key.

            result:
                The job summary.

        Process:
            1. Set the status to completed and store the result.

        Output:
            None.
        """
        self.jobs[job_id].status, self.jobs[job_id].result = "completed", result

    def mark_failed(self, job_id, error_message):
        """
        Purpose:
            Set the job to failed with its error message.

        Inputs:
            job_id:
                The job's primary key.

            error_message:
                Why it failed.

        Process:
            1. Set the status to failed and store the message.

        Output:
            None.
        """
        self.jobs[job_id].status, self.jobs[job_id].error_message = "failed", error_message


class FakeStorage:
    """
    Purpose:
        Stands in for EvidenceStorageService: keeps uploads in a list.

    Attributes:
        uploaded:
            Source names of every evidence upload.

    Main operations:
        - upload_evidence(): record the upload and return a predictable evidence
          URL.
        - download_evidence(): return fixed JPEG bytes for any evidence URL.
        - ensure_bucket(): do nothing (there is no bucket).

    Lifecycle:
        Created fresh for each test by the fakes fixture; tests read its
        uploaded list.
    """
    def __init__(self):
        """
        Purpose:
            Start with no uploads.

        Inputs:
            None.

        Process:
            1. Create an empty uploaded list.

        Output:
            None.
        """
        self.uploaded = []

    def upload_evidence(self, frame, source_name):
        """
        Purpose:
            Record the upload and return a predictable evidence URL.

        Inputs:
            frame:
                The evidence image (ignored).

            source_name:
                The video's file name.

        Process:
            1. Record the source name.
            2. Return an evidence URL built from it.

        Output:
            An evidence URL built from the source name.
        """
        self.uploaded.append(source_name)
        return f"http://localhost:9000/traffic-data/violations/{source_name}/1.jpg"

    def download_evidence(self, evidence_url):
        """
        Purpose:
            Return fixed JPEG bytes for any evidence URL.

        Inputs:
            evidence_url:
                Any evidence URL.

        Process:
            1. Return fixed bytes with content type image/jpeg.

        Output:
            Fixed JPEG bytes for any evidence URL.
        """
        return b"jpeg-bytes", "image/jpeg"

    def ensure_bucket(self):
        """
        Purpose:
            Do nothing (there is no bucket).

        Inputs:
            None.

        Process:
            1. Nothing: the fake has no bucket.

        Output:
            None.
        """
        pass


class FakeProducer:
    """
    Purpose:
        Stands in for ViolationEventProducer: keeps published events in a list.

    Attributes:
        events:
            Every ViolationEvent that was published.

    Main operations:
        - publish(): record the event instead of sending it to Kafka.

    Lifecycle:
        Created fresh for each test by the fakes fixture; tests read its events
        list.
    """
    def __init__(self):
        """
        Purpose:
            Start with no events.

        Inputs:
            None.

        Process:
            1. Create an empty events list.

        Output:
            None.
        """
        self.events = []

    def publish(self, event):
        """
        Purpose:
            Record the event instead of sending it to Kafka.

        Inputs:
            event:
                The ViolationEvent that would be sent.

        Process:
            1. Append the event to the list.

        Output:
            None.
        """
        self.events.append(event)


@pytest.fixture
def fakes(tmp_path):
    """
    Purpose:
        Build an InferenceService wired to the fakes.

    Inputs:
        tmp_path:
            pytest's per-test temporary folder (for job output).

    Process:
        1. Create the three fakes.
        2. Point INFERENCE_OUTPUT_DIR at the temp folder.
        3. Build an InferenceService on the fakes and return everything in a
           namespace.

    Output:
        A namespace with dao, storage, producer and service, so tests can
        inspect what the service did.
    """
    ns = SimpleNamespace(dao=FakeJobDAO(), storage=FakeStorage(), producer=FakeProducer())
    os.environ["INFERENCE_OUTPUT_DIR"] = str(tmp_path / "outputs")
    ns.service = InferenceService(job_service=JobService(ns.dao), evidence_storage=ns.storage,
                                  event_producer=ns.producer)
    return ns


@pytest.fixture
def client(fakes):
    """
    Purpose:
        Yield a test client whose InferenceService uses the fakes.

    Inputs:
        fakes:
            The wired fakes (provides the service).

    Process:
        1. Override get_inference_service to return the fake-backed service.
        2. Yield a TestClient (the lifespan is not run).
        3. Remove the override after the test.

    Output:
        Yields the test client.
    """
    app.dependency_overrides[get_inference_service] = lambda: fakes.service
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, role="admin"):
    """
    Purpose:
        Set a signed access_token cookie on the client.

    Inputs:
        client:
            The test client.

        role:
            The role in the token.

    Process:
        1. Sign a token with the given role and set it as the access_token
           cookie.

    Output:
        None.
    """
    client.cookies.set("access_token", make_token(role=role))
