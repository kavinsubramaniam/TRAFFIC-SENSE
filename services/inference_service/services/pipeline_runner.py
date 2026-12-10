"""
MODULE: pipeline_runner.py

Purpose:
    Run the DeepStream pipeline for one video and pick each violation's evidence.

    Why a subprocess: a GPU or GStreamer failure then only fails that job and
    never hangs or crashes the API process. The pipeline script
    (pipeline/deepstream/src/run_pipeline.py) writes an annotated MP4 and an
    events file: one JSON line per violation plus a summary line.

    Evidence is cut from the ORIGINAL video (full resolution, no boxes drawn),
    at the sharpest of the candidate frames the pipeline chose for each vehicle.

Responsibilities:
    - What one pipeline run produced (PipelineResult).
    - Build the pipeline's command line (build_command).
    - Read the pipeline's JSON-lines events file into a PipelineResult
      (parse_events).
    - Process one video with DeepStream in a child process (run_pipeline).
    - Yield (index, frame) for the wanted frames of a video, in one pass
      (iter_frames).
    - Return the wanted frames as a dict (for small videos and tests)
      (read_frames).
    - Cut the vehicle out of a full-resolution source frame (crop_evidence).
    - Score how sharp an image is: variance of the Laplacian (sharpness).
    - Pick the best evidence image for each violation (best_evidence).
"""

import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)

SERVICE_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_SCRIPT = SERVICE_ROOT / "pipeline" / "deepstream" / "src" / "run_pipeline.py"
TIMEOUT_SECONDS = int(os.getenv("PIPELINE_TIMEOUT_SECONDS", "3600"))  # one pipeline run
EVIDENCE_PADDING = 0.5  # extra space around the vehicle, as a share of its size


@dataclass
class PipelineResult:
    """
    Purpose:
        What one pipeline run produced.

    Attributes:
        output_video:
            The annotated MP4.

        frames:
            Frames the pipeline read.

        detections:
            Detector boxes over all frames.

        violations:
            One record per violating vehicle: track_id, violation_type,
            confidence, stream_size and up to 3 candidate frames with boxes.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by parse_events() after each pipeline run, read by
        InferenceService._process to build the job summary, then discarded.
    """
    output_video: Path
    frames: int = 0
    detections: int = 0
    violations: list[dict] = field(default_factory=list)


def build_command(video_path: Path, output_video: Path, events_path: Path, frame_stride: int) -> list[str]:
    """
    Purpose:
        Build the pipeline's command line.

    Inputs:
        video_path:
            The uploaded video.

        output_video:
            Where to write the annotated MP4.

        events_path:
            Where to write the JSON-lines events.

        frame_stride:
            Detector runs on every Nth frame. DeepStream's "interval" counts the
            frames skipped between runs, so stride N -> interval N-1.

    Process:
        1. Start with the current Python interpreter and run_pipeline.py.
        2. Add the input, output and events paths.
        3. Convert the stride to DeepStream's interval (stride - 1, at least
           0).

    Output:
        The argv list for subprocess.run (no shell, so no quoting issues).
    """
    return [
        sys.executable, str(PIPELINE_SCRIPT),
        "--input", str(video_path),
        "--output", str(output_video),
        "--events", str(events_path),
        "--interval", str(max(0, frame_stride - 1)),
    ]


def parse_events(events_path: Path, output_video: Path) -> PipelineResult:
    """
    Purpose:
        Read the pipeline's JSON-lines events file into a PipelineResult.

    Inputs:
        events_path:
            The events file.

        output_video:
            The annotated MP4 (stored on the result).

    Process:
        1. Read the events file line by line as JSON.
        2. Collect violation records; take frame and detection counts from the
           summary record.
        3. Return them as a PipelineResult.

    Output:
        A PipelineResult with the violations and the frame and detection
        counts.
    """
    result = PipelineResult(output_video=output_video)
    for line in events_path.read_text().splitlines():
        record = json.loads(line)
        if record["type"] == "violation":
            result.violations.append(record)
        elif record["type"] == "summary":
            result.frames = record["frames"]
            result.detections = record["detections"]
    return result


def run_pipeline(video_path: Path, output_dir: Path, frame_stride: int) -> PipelineResult:
    """
    Purpose:
        Process one video with DeepStream in a child process.

    Inputs:
        video_path:
            The uploaded video.

        output_dir:
            This job's working folder (created if missing).

        frame_stride:
            Detector runs on every Nth frame.

    Process:
        1. Create the job folder and choose the output and events paths.
        2. Run the pipeline script as a child process, capturing its output,
           with a timeout.
        3. Raise with the last 20 log lines if it failed or wrote no events
           file.
        4. Parse the events file and return the result.

    Output:
        The parsed PipelineResult.

        Errors:
            RuntimeError: With the last 20 log lines when the pipeline fails.
            subprocess.TimeoutExpired: After PIPELINE_TIMEOUT_SECONDS.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    output_video = output_dir / "annotated.mp4"
    events_path = output_dir / "events.jsonl"
    command = build_command(video_path, output_video, events_path, frame_stride)
    logger.info("Running DeepStream pipeline: %s", " ".join(command))
    # capture_output: the logs are only shown if the run fails.
    completed = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    if completed.returncode != 0 or not events_path.is_file():
        tail = "\n".join((completed.stdout + completed.stderr).splitlines()[-20:])
        raise RuntimeError(f"DeepStream pipeline failed (exit {completed.returncode}):\n{tail}")
    return parse_events(events_path, output_video)


def iter_frames(video_path: Path, indices: set[int]):
    """
    Purpose:
        Yield (index, frame) for the wanted frames of a video, in one pass.

        Reads sequentially: grab() skips a frame cheaply, retrieve() decodes only
        the wanted ones, and reading stops after the last wanted index. Sequential
        reading is frame-accurate even for variable-frame-rate phone videos, where
        seeking (CAP_PROP_POS_FRAMES) can land on the wrong frame. Frames are
        yielded one at a time because a 4K frame is about 25 MB: callers crop and
        drop it instead of keeping them all.

    Inputs:
        video_path:
            The video to read.

        indices:
            Frame numbers to return (0-based).

    Process:
        1. Return at once when no frames are wanted.
        2. Open the video and step through it with grab() up to the last wanted
           index.
        3. Decode and yield only the wanted frames; stop early if the video
           ends.
        4. Release the video.

    Output:
        Yields (frame index, BGR image) in increasing index order.
    """
    if not indices:
        return
    last = max(indices)
    capture = cv2.VideoCapture(str(video_path))
    try:
        for index in range(last + 1):
            if not capture.grab():
                break
            if index in indices:
                ok, frame = capture.retrieve()
                if ok:
                    yield index, frame
    finally:
        capture.release()


def read_frames(video_path: Path, indices: set[int]) -> dict[int, np.ndarray]:
    """
    Purpose:
        Return the wanted frames as a dict (for small videos and tests).

    Inputs:
        video_path:
            The video to read.

        indices:
            Frame numbers to return.

    Process:
        1. Collect iter_frames() into a dict of index -> frame.

    Output:
        The wanted frames as a dict (for small videos and tests).
    """
    return dict(iter_frames(video_path, indices))


def crop_evidence(frame: np.ndarray, bbox: list[int], stream_size: list[int]) -> np.ndarray:
    """
    Purpose:
        Cut the vehicle out of a full-resolution source frame.

    Inputs:
        frame:
            The source frame (any resolution).

        bbox:
            x, y, width, height in pipeline (stream) pixels.

        stream_size:
            The pipeline's frame size, e.g. [1920, 1080].

    Process:
        1. Scale the box to the source frame. Each axis is scaled on its own
           because nvstreammux stretches every video to the stream size.
        2. Add EVIDENCE_PADDING on each side, clipped to the frame edges.

    Output:
        The crop, as a view into frame (copy it to keep it).
    """
    # 1. Scale the box to the source frame. Each axis is scaled on its own
    # because nvstreammux stretches every video to the stream size.
    height, width = frame.shape[:2]
    scale_x, scale_y = width / stream_size[0], height / stream_size[1]
    x, y, w, h = bbox[0] * scale_x, bbox[1] * scale_y, bbox[2] * scale_x, bbox[3] * scale_y
    # 2. Add EVIDENCE_PADDING on each side, clipped to the frame edges.
    pad_x, pad_y = w * EVIDENCE_PADDING, h * EVIDENCE_PADDING
    left, top = max(0, int(x - pad_x)), max(0, int(y - pad_y))
    right, bottom = min(width, int(x + w + pad_x)), min(height, int(y + h + pad_y))
    return frame[top:bottom, left:right]


def sharpness(image: np.ndarray) -> float:
    """
    Purpose:
        Score how sharp an image is: variance of the Laplacian.

        The Laplacian responds to edges; a blurred image has weak edges, so the
        variance of the response is low. Fast and needs no reference image.

    Inputs:
        image:
            A BGR image.

    Process:
        1. Convert the image to grayscale.
        2. Apply the Laplacian (edge response) and return its variance.

    Output:
        The variance of the Laplacian; higher means sharper.
    """
    return float(cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def best_evidence(video_path: Path, violations: list[dict]) -> list[np.ndarray]:
    """
    Purpose:
        Pick the best evidence image for each violation.

    Inputs:
        video_path:
            The ORIGINAL uploaded video (full resolution, nothing drawn on it),
            not the annotated output.

        violations:
            Pipeline records, each with "candidates" and "stream_size".

    Process:
        1. Map frame index -> the (violation number, candidate box) pairs that
           need it, so every frame is decoded once even if several violations
           use it.
        2. Crop while reading, keeping only crops (full 4K frames are
           discarded).
        3. Per violation, keep the crop with the highest sharpness x area: sharp
           (no motion blur) and close to the camera (more plate pixels).

    Output:
        One image per violation, in the same order.

        Errors:
            RuntimeError: When a violation has no readable candidate frame.
    """
    # 1. Map frame index -> the (violation number, candidate box) pairs that
    # need it, so every frame is decoded once even if several violations use it.
    wanted: dict[int, list[tuple[int, list[int]]]] = {}
    for number, violation in enumerate(violations):
        for candidate in violation["candidates"]:
            wanted.setdefault(candidate["frame_index"], []).append((number, candidate["bbox"]))

    # 2. Crop while reading, keeping only crops (full 4K frames are discarded).
    crops: list[list[np.ndarray]] = [[] for _ in violations]
    for index, frame in iter_frames(video_path, set(wanted)):
        for number, bbox in wanted[index]:
            crop = crop_evidence(frame, bbox, violations[number]["stream_size"])
            if crop.size:
                crops[number].append(crop.copy())  # copy: a slice would keep the whole frame alive

    # 3. Per violation, keep the crop with the highest sharpness x area:
    # sharp (no motion blur) and close to the camera (more plate pixels).
    images = []
    for violation, options in zip(violations, crops):
        if not options:
            raise RuntimeError(f"No evidence frame for track {violation.get('track_id')}")
        images.append(max(options, key=lambda crop: sharpness(crop) * crop.shape[0] * crop.shape[1]))
    return images
