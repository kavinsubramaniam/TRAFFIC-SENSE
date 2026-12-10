"""
MODULE: test_routes.py

Purpose:
    Inference service route tests: cookie auth, staff-only access, direct
    upload, evidence.

    Run from services/inference_service: python -m pytest

Responsibilities:
    - Check cookie authentication and the staff-only rule.
    - Check the upload flow: job, evidence, event, failures, file type, size
      and stride limits.
    - Check CORS, the cross-site upload block and evidence headers.
"""

from pathlib import Path

import pytest

import services.inference_service as inference_module
from conftest import login, make_token
from services.pipeline_runner import PipelineResult


@pytest.fixture
def fake_pipeline(monkeypatch):
    """
    Purpose:
        Replace DeepStream and evidence picking: 100 frames, one violation.

    Inputs:
        monkeypatch:
            pytest's patching helper.

    Process:
        1. Define one violation record.
        2. Replace run_pipeline with a fake that checks the upload and returns
           100 frames and that violation.
        3. Replace best_evidence with a fake that checks it gets the original
           upload.

    Output:
        None.
    """
    violation = {"violation_type": "no_helmet", "track_id": 4, "confidence": 0.87, "stream_size": [1920, 1080],
                 "candidates": [{"frame_index": 5, "bbox": [1, 2, 3, 4]}]}

    def run(video_path, output_dir, frame_stride):
        """
        Purpose:
            Stand in for run_pipeline: check the upload reached it, return one
            violation.

        Inputs:
            video_path:
                The temp file of the upload.

            output_dir:
                The job folder.

            frame_stride:
                The stride (ignored).

        Process:
            1. Check the file holds the uploaded bytes.
            2. Return a PipelineResult with one violation.

        Output:
            A PipelineResult with 100 frames and one violation.
        """
        assert Path(video_path).read_bytes() == b"fake-video"
        return PipelineResult(output_video=output_dir / "annotated.mp4", frames=100, detections=40,
                              violations=[violation])

    def evidence(video_path, violations):
        """
        Purpose:
            Stand in for best_evidence: check it gets the original upload,
            return one crop.

        Inputs:
            video_path:
                The temp file of the upload.

            violations:
                The violation records.

        Process:
            1. Check it received the original upload and the violation.
            2. Return one fake crop.

        Output:
            A list with one fake crop.
        """
        # Evidence is cut from the uploaded video, not the annotated output.
        assert Path(video_path).read_bytes() == b"fake-video" and violations == [violation]
        return [b"crop"]

    monkeypatch.setattr(inference_module, "run_pipeline", run)
    monkeypatch.setattr(inference_module, "best_evidence", evidence)


def upload(client, name="clip.mp4", data=b"fake-video", **params):
    """
    Purpose:
        Upload a file to the video route.

    Inputs:
        client:
            The test client.

        name:
            The file name sent.

        data:
            The file content.

        **params:
            Query parameters, e.g. frame_stride=2.

    Process:
        1. POST the file to /inference_service/process/video with the query
           parameters.
        2. Return the response.

    Output:
        The response.
    """
    return client.post("/inference_service/process/video", params=params, files={"file": (name, data, "video/mp4")})


def test_health(client):
    """The health route answers without a cookie."""
    assert client.get("/health").status_code == 200


def test_no_cookie_is_401(client):
    """Routes need the access_token cookie."""
    assert client.get("/inference_service/jobs").status_code == 401
    assert upload(client).status_code == 401


def test_expired_cookie_is_401(client):
    """An expired token is refused."""
    client.cookies.set("access_token", make_token(minutes=-5))
    assert client.get("/inference_service/jobs").status_code == 401


@pytest.mark.parametrize("path", ["/inference_service/jobs", "/inference_service/evidence?evidence_url=violations/a.jpg"])
def test_citizen_is_403(client, path):
    """Citizens cannot use any inference route."""
    login(client, "citizen")
    assert client.get(path).status_code == 403


def test_upload_runs_job_and_publishes_violation(client, fakes, fake_pipeline):
    """An upload queues a job that completes, stores evidence and publishes one event."""
    login(client, "validator")
    response = upload(client, frame_stride=3)
    assert response.status_code == 202 and response.json()["status"] == "queued"

    job = client.get(f"/inference_service/jobs/{response.json()['job_id']}").json()  # background task already ran
    assert job["status"] == "completed"
    assert job["result"]["processed_frames"] == 100 and len(job["result"]["violations"]) == 1
    assert fakes.producer.events[0].vehicle_number is None  # entered later by the verifier
    assert fakes.producer.events[0].evidence_url.endswith("/violations/clip.mp4/1.jpg")


def test_pipeline_failure_marks_job_failed(client, fakes, monkeypatch):
    """A pipeline error marks the job failed with its message."""
    def boom(*args):
        """
        Purpose:
            Fail like a crashed pipeline.

        Inputs:
            *args:
                Ignored.

        Process:
            1. Raise RuntimeError like a crashed pipeline.

        Output:
            None.
        """
        raise RuntimeError("GPU on fire")

    monkeypatch.setattr(inference_module, "run_pipeline", boom)
    login(client)
    job_id = upload(client).json()["job_id"]
    job = client.get(f"/inference_service/jobs/{job_id}").json()
    assert job["status"] == "failed" and "GPU on fire" in job["error_message"]


def test_upload_rejects_non_video(client):
    """A file that isn't a video is refused with 400."""
    login(client)
    assert upload(client, name="notes.txt").status_code == 400


def test_upload_over_size_limit_is_413(client, fakes):
    """An upload over the size limit is refused with 413 and no job is created."""
    fakes.service.max_upload_bytes = 4
    login(client)
    assert upload(client, data=b"0123456789").status_code == 413
    assert fakes.dao.jobs == {}  # no job created


def test_frame_stride_is_validated(client):
    """frame_stride outside 1-30 is refused with 422."""
    login(client)
    assert upload(client, frame_stride=0).status_code == 422


def test_unknown_job_is_404(client):
    """Reading a job that doesn't exist gives 404."""
    login(client)
    assert client.get("/inference_service/jobs/999").status_code == 404


def test_evidence_for_staff(client):
    """Staff can read an evidence image."""
    login(client)
    response = client.get("/inference_service/evidence", params={"evidence_url": "violations/a.jpg"})
    assert response.status_code == 200 and response.content == b"jpeg-bytes"
    assert response.headers["content-type"] == "image/jpeg"


def test_cors_allows_frontend_with_cookies(client):
    """The CORS preflight allows the frontend origin with credentials."""
    response = client.options("/inference_service/process/video", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cross_site_upload_is_refused(client, fakes):
    """An upload from another website's origin is refused with 403."""
    login(client)
    response = client.post("/inference_service/process/video", headers={"Origin": "http://localhost:3000"},
                           files={"file": ("clip.mp4", b"fake-video", "video/mp4")})
    assert response.status_code == 403 and fakes.dao.jobs == {}


def test_evidence_response_headers(client):
    """Evidence is sent with private caching and nosniff."""
    login(client)
    response = client.get("/inference_service/evidence", params={"evidence_url": "violations/a.jpg"})
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"].startswith("private")
