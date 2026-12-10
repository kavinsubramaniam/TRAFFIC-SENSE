"""
MODULE: extract_frames.py

Purpose:
    Step 2 of ingestion: sample every Nth frame of each video into MinIO as JPEG.

    Videos are decoded straight from the MinIO object stream with PyAV, so no
    video is ever written to local disk.

Responsibilities:
    - Return the object name for one sampled frame (frame_object_name).
    - Return the frame numbers kept for a video: 0, stride, 2*stride,
      (sampled_indices).
    - Decode one video from MinIO and upload every stride-th frame as JPEG
      (extract_video_frames).
    - Sample frames from every indexed video (ZenML step) (extract_frames).
"""

import io
import logging
from pathlib import PurePosixPath

import av
import cv2
from zenml import step

from traffic_sense_ml.clients import bucket_name, minio_client

logger = logging.getLogger(__name__)


def frame_object_name(frames_prefix: str, video_path: str, frame_index: int) -> str:
    """
    Purpose:
        Return the object name for one sampled frame.

        e.g. frames_for_labeling/video105_000300.jpg. The zero-padded index keeps
        names sorted in video order and unique per video.

    Inputs:
        frames_prefix:
            Folder for sampled frames.

        video_path:
            The source video's object name.

        frame_index:
            Frame number in the video.

    Process:
        1. Return "<prefix>/<video name>_<frame index, 6 digits>.jpg".

    Output:
        The object name for one sampled frame.
    """
    return f"{frames_prefix}/{PurePosixPath(video_path).stem}_{frame_index:06d}.jpg"


def sampled_indices(total_frames: int, stride: int) -> range:
    """
    Purpose:
        Return the frame numbers kept for a video: 0, stride, 2*stride, ...

    Inputs:
        total_frames:
            Frames in the video.

        stride:
            Keep every Nth frame.

    Process:
        1. Raise ValueError if stride is below 1.
        2. Return 0, stride, 2*stride, ... below total_frames.

    Output:
        The frame numbers kept for a video: 0, stride, 2*stride, ...

        Errors:
            ValueError: When stride < 1.
    """
    if stride < 1:
        raise ValueError("stride must be >= 1")
    return range(0, total_frames, stride)


def extract_video_frames(video_path: str, stride: int, frames_prefix: str) -> list[str]:
    """
    Purpose:
        Decode one video from MinIO and upload every stride-th frame as JPEG.

    Inputs:
        video_path:
            The video's object name.

        stride:
            Keep every Nth frame.

        frames_prefix:
            Folder for the frames.

    Process:
        1. Open the video as a stream from MinIO and decode it with PyAV.
        2. Skip frames that are not on the stride; JPEG-encode the rest (skip
           any that fail).
        3. Upload each JPEG to MinIO under frames_prefix.
        4. Close the stream and return the frame object names.

    Output:
        Object names of the frames saved.
    """
    client, bucket = minio_client(), bucket_name()
    response = client.get_object(bucket, video_path)  # a stream; PyAV reads it as it decodes
    saved = []
    try:
        with av.open(response) as container:
            for index, frame in enumerate(container.decode(video=0)):
                # Every frame must be decoded (videos are compressed relative to
                # earlier frames), but only every stride-th one is kept.
                if index % stride:
                    continue
                ok, jpeg = cv2.imencode(".jpg", frame.to_ndarray(format="bgr24"))
                if not ok:
                    logger.warning("Could not encode frame %d of %s", index, video_path)
                    continue
                data = jpeg.tobytes()
                name = frame_object_name(frames_prefix, video_path, index)
                client.put_object(bucket, name, io.BytesIO(data), len(data), content_type="image/jpeg")
                saved.append(name)
    finally:
        response.close()
        response.release_conn()
    logger.info("Saved %d frames from %s", len(saved), video_path)
    return saved


@step(enable_cache=False)
def extract_frames(video_paths: list[str], frame_stride: int, frames_prefix: str) -> list[str]:
    """
    Purpose:
        Sample frames from every indexed video (ZenML step).

        Caching is off: the result depends on MinIO's contents, not only on the
        arguments, so a cached result could be stale.

    Inputs:
        video_paths:
            Object names from index_videos.

        frame_stride:
            Keep every Nth frame.

        frames_prefix:
            Folder for the frames.

    Process:
        1. Raise ValueError if frame_stride is below 1.
        2. Extract frames from each video in turn.
        3. Return all frame object names.

    Output:
        Object names of all frames saved.
    """
    if frame_stride < 1:
        raise ValueError("frame_stride must be >= 1")
    frames: list[str] = []
    for video_path in video_paths:
        frames.extend(extract_video_frames(video_path, frame_stride, frames_prefix))
    logger.info("Extracted %d frames from %d videos", len(frames), len(video_paths))
    return frames
