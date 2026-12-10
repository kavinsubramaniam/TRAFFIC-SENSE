"""
MODULE: test_components.py

Purpose:
    Inference component tests: evidence storage, pipeline runner helpers, the
    violation rule, Kafka.

    Run from services/inference_service: python -m pytest

Responsibilities:
    - Check evidence object names and the violations/ restriction.
    - Check the pipeline runner helpers: command, events parsing, frame
      reading, cropping and best-frame choice.
    - Check the violation rule and candidate selection.
    - Check that publish fails when Kafka does not acknowledge.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi import HTTPException

from services.evidence_storage import EvidenceStorageService
from services.pipeline_runner import best_evidence, build_command, crop_evidence, parse_events, read_frames, sharpness
from violation_rules import MIN_CANDIDATE_GAP, MIN_NO_HELMET_FRAMES, MIN_TRACK_FRAMES, TOP_CANDIDATES, Track


# Evidence storage
@pytest.fixture
def storage():
    """
    Purpose:
        Return an EvidenceStorageService with a dummy MinIO client (never called).

    Inputs:
        None.

    Process:
        1. Build an EvidenceStorageService with a placeholder client (no calls
           are made).

    Output:
        An EvidenceStorageService with a dummy MinIO client (never called).
    """
    return EvidenceStorageService(client=object())  # no MinIO calls in these tests


@pytest.mark.parametrize("reference,expected", [
    ("http://localhost:9000/traffic-data/violations/v1/a.jpg", "violations/v1/a.jpg"),
    ("violations/v1/a.jpg", "violations/v1/a.jpg"),
    ("/traffic-data/violations/a.jpg", "violations/a.jpg"),
])
def test_resolve_evidence_object(storage, reference, expected):
    """Evidence URLs and bare object names resolve to the object name."""
    assert storage.resolve_object_name(reference) == expected


@pytest.mark.parametrize("reference", [
    "raw_videos/video1.mp4",                        # not evidence
    "http://localhost:9000/traffic-data/datasets/x.zip",
    "violations/../datasets/x.zip",                 # path traversal
    "",
])
def test_non_evidence_objects_are_404(storage, reference):
    """Objects outside violations/ or with '..' are refused with 404."""
    with pytest.raises(HTTPException) as exc:
        storage.resolve_object_name(reference)
    assert exc.value.status_code == 404


def test_object_name_layout():
    """Object names are violations/<video>/<timestamp>_<random>.jpg."""
    name = EvidenceStorageService.build_object_name("uploads/video119.mp4")
    assert name.startswith("violations/video119/") and name.endswith(".jpg")


# Pipeline runner
def test_build_command_maps_stride_to_interval(tmp_path):
    """frame_stride N becomes DeepStream interval N-1."""
    command = build_command(Path("in.mp4"), Path("out.mp4"), Path("ev.jsonl"), frame_stride=5)
    assert command[1].endswith("pipeline/deepstream/src/run_pipeline.py")
    assert command[command.index("--interval") + 1] == "4"
    assert build_command(Path("a"), Path("b"), Path("c"), 1)[-1] == "0"


def test_parse_events(tmp_path):
    """The events file is split into violations and the summary counts."""
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"type": "violation", "track_id": 4, "confidence": 0.9, "stream_size": [1920, 1080], '
        '"candidates": [{"frame_index": 7, "bbox": [1, 2, 3, 4]}]}\n'
        '{"type": "summary", "frames": 120, "detections": 33}\n'
    )
    result = parse_events(events, tmp_path / "out.mp4")
    assert result.frames == 120 and result.detections == 33 and result.violations[0]["candidates"][0]["frame_index"] == 7


def write_video(path, frames):
    """
    Purpose:
        Write a small synthetic video to disk.

    Inputs:
        path:
            Where to write it.

        frames:
            The frames (BGR images), all the same size.

    Process:
        1. Open an MJPG VideoWriter sized to the first frame.
        2. Write every frame and close the file.

    Output:
        None.
    """
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, frames[0].shape[1::-1])
    for frame in frames:
        writer.write(frame)
    writer.release()


def test_read_frames_returns_exactly_the_wanted_frames(tmp_path):
    """Only the requested frames are returned, by index."""
    video = tmp_path / "v.avi"
    write_video(video, [np.full((40, 60, 3), i * 20, dtype=np.uint8) for i in range(8)])
    frames = read_frames(video, {2, 5})
    assert set(frames) == {2, 5}
    assert abs(int(frames[2].mean()) - 40) <= 3 and abs(int(frames[5].mean()) - 100) <= 3
    assert read_frames(video, set()) == {}


def test_crop_scales_box_from_stream_to_source():
    """A box in 1920x1080 stream pixels is scaled to the 4K source."""
    frame = np.zeros((200, 400, 3), dtype=np.uint8)  # source is 2x the 200x100 stream
    crop = crop_evidence(frame, [50, 20, 40, 20], [200, 100])
    assert crop.shape[:2] == (80, 160)  # box 80x40 in source + 50% padding each side
    edge = crop_evidence(frame, [0, 0, 40, 20], [200, 100])
    assert edge.shape[:2] == (60, 120)  # clipped at the top-left corner


def test_best_evidence_prefers_the_sharp_candidate(tmp_path):
    """Between a sharp and a blurred candidate, the sharp one is chosen."""
    rng = np.random.default_rng(0)
    sharp = rng.integers(0, 255, (100, 200, 3), dtype=np.uint8)
    blurred = cv2.GaussianBlur(sharp, (15, 15), 5)
    video = tmp_path / "v.avi"
    write_video(video, [blurred, sharp, blurred])
    violation = {"track_id": 1, "stream_size": [200, 100],
                 "candidates": [{"frame_index": 0, "bbox": [50, 25, 100, 50]},
                                {"frame_index": 1, "bbox": [50, 25, 100, 50]}]}
    [image] = best_evidence(video, [violation])
    assert sharpness(image) > sharpness(crop_evidence(blurred, [50, 25, 100, 50], [200, 100]))


def test_best_evidence_without_frames_fails(tmp_path):
    """A violation whose candidate frames can't be read raises RuntimeError."""
    video = tmp_path / "v.avi"
    write_video(video, [np.zeros((40, 60, 3), dtype=np.uint8)])
    with pytest.raises(RuntimeError):
        best_evidence(video, [{"track_id": 3, "stream_size": [60, 40],
                               "candidates": [{"frame_index": 99, "bbox": [0, 0, 10, 10]}]}])


# Violation rule
def observe(track, label, n, confidence=0.8):
    """
    Purpose:
        Feed a track the same observation n times.

    Inputs:
        track:
            The Track to update.

        label:
            The helmet label.

        n:
            How many frames.

        confidence:
            The detector confidence.

    Process:
        1. Call track.observe with the label and confidence n times.

    Output:
        None.
    """
    for _ in range(n):
        track.observe(label, confidence)


def test_violation_needs_enough_no_helmet_frames():
    """The rule needs MIN_NO_HELMET_FRAMES 'no_helmet' frames."""
    track = Track()
    observe(track, "no_helmet", MIN_NO_HELMET_FRAMES - 1)
    assert not track.update_violation()
    observe(track, "no_helmet", 1)
    assert track.update_violation()


def test_helmet_majority_is_not_a_violation():
    """More 'helmet' than 'no_helmet' frames is not a violation."""
    track = Track()
    observe(track, "no_helmet", MIN_NO_HELMET_FRAMES)
    observe(track, "helmet", MIN_NO_HELMET_FRAMES)
    assert not track.update_violation()


def test_violation_stays_set():
    """Once a vehicle is a violator, later helmet frames don't clear it."""
    track = Track()
    observe(track, "no_helmet", max(MIN_TRACK_FRAMES, MIN_NO_HELMET_FRAMES))
    assert track.update_violation()
    observe(track, "helmet", 100)  # later helmet labels don't undo it
    assert track.update_violation()


def test_tracker_only_frames_keep_last_confidence():
    """Frames the detector skipped (-0.1) keep the last real confidence."""
    track = Track()
    track.observe(None, 0.91)
    track.observe(None, -0.1)  # frame skipped by the detector
    assert track.confidence == 0.91 and track.frames == 2


def test_keeps_biggest_most_confident_candidates():
    """Only the TOP_CANDIDATES best-scoring frames are kept, best first."""
    track = Track()
    for i, size in enumerate([10, 50, 20, 40, 30, 60]):
        track.observe("no_helmet", 0.9, frame_index=i * 10, bbox=(0, 0, size, size))
    assert len(track.candidates) == TOP_CANDIDATES
    assert [c.frame_index for c in track.candidates] == [50, 10, 30]  # sizes 60, 50, 40


def test_tracker_predicted_boxes_are_never_candidates():
    """Tracker-predicted boxes (confidence -0.1) never become evidence."""
    track = Track()
    track.observe("no_helmet", -0.1, frame_index=1, bbox=(0, 0, 500, 500))
    assert track.candidates == []


def test_candidates_are_spaced_apart():
    """Kept candidates are at least MIN_CANDIDATE_GAP frames apart."""
    track = Track()
    for i in range(10):  # a growing box on consecutive frames
        track.observe("no_helmet", 0.9, frame_index=i, bbox=(0, 0, 10 + i, 10 + i))
    frames = sorted(c.frame_index for c in track.candidates)
    assert all(b - a >= MIN_CANDIDATE_GAP for a, b in zip(frames, frames[1:]))
    assert frames[-1] == 9  # the biggest one is kept


# Kafka producer

def test_publish_fails_when_kafka_does_not_acknowledge(monkeypatch):
    """publish raises when Kafka leaves the message undelivered."""
    from datetime import datetime

    from schemas import ViolationEvent
    from services import violation_producer

    class SilentProducer:
        """
        Purpose:
            A Kafka producer that never delivers anything.

        Attributes:
            None:
                It keeps nothing; it drops every message.

        Main operations:
            - produce(): accept the message and drop it.
            - flush(): report one message still undelivered.

        Lifecycle:
            Created by ViolationEventProducer in place of the real Kafka
            producer, for this one test.
        """
        def __init__(self, config):
            """
            Purpose:
                Accept the producer config like the real class does.

            Inputs:
                config:
                    The Kafka settings (ignored).

            Process:
                1. Nothing to set up.

            Output:
                None.
            """
            pass

        def produce(self, topic, payload):
            """
            Purpose:
                Accept the message and drop it.

            Inputs:
                topic:
                    The topic (ignored).

                payload:
                    The message (ignored).

            Process:
                1. Drop the message.

            Output:
                None.
            """
            pass

        def flush(self, timeout):
            """
            Purpose:
                Report one message still undelivered.

            Inputs:
                timeout:
                    The wait limit (ignored).

            Process:
                1. Return 1: one message still undelivered.

            Output:
                1, the number of undelivered messages.
            """
            return 1  # one message still undelivered

    monkeypatch.setattr(violation_producer, "Producer", SilentProducer)
    event = ViolationEvent(violation_type="no_helmet", source="v.mp4", evidence_url="violations/a.jpg",
                           confidence_score=0.9, timestamp=datetime(2026, 1, 1))
    with pytest.raises(RuntimeError):
        violation_producer.ViolationEventProducer().publish(event)
