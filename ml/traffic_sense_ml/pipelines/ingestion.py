"""
MODULE: ingestion.py

Purpose:
    Ingestion pipeline: tagged videos in MinIO -> sampled frames -> Roboflow
    for labelling.

Responsibilities:
    - Index tagged videos, sample frames from them, and upload new frames
      (ingestion_pipeline).
"""

from zenml import pipeline

from traffic_sense_ml.steps.ingestion.extract_frames import extract_frames
from traffic_sense_ml.steps.ingestion.index_videos import index_videos
from traffic_sense_ml.steps.ingestion.upload_frames import upload_frames


@pipeline(name="data_ingestion")
def ingestion_pipeline(
    video_prefix: str,
    tag_key: str,
    tag_value: str,
    frame_stride: int,
    frames_prefix: str,
    roboflow_project: str,
    upload_log: str,
) -> None:
    """
    Purpose:
        Index tagged videos, sample frames from them, and upload new frames.

        ZenML passes each step's output to the next and records every run.
        The arguments are the fields of IngestionConfig.

    Inputs:
        video_prefix:
            MinIO folder to search for videos.

        tag_key:
            Object tag that marks a video for labelling.

        tag_value:
            Value that tag must have.

        frame_stride:
            Keep every Nth frame.

        frames_prefix:
            MinIO folder for the extracted frames.

        roboflow_project:
            Roboflow project to upload to.

        upload_log:
            MinIO object holding the upload log CSV.

    Process:
        1. Find the tagged videos (index_videos).
        2. Extract every Nth frame to MinIO (extract_frames).
        3. Upload the frames not yet in the log to Roboflow (upload_frames).

    Output:
        None.
    """
    videos = index_videos(prefix=video_prefix, tag_key=tag_key, tag_value=tag_value)
    frames = extract_frames(video_paths=videos, frame_stride=frame_stride, frames_prefix=frames_prefix)
    upload_frames(frame_paths=frames, roboflow_project_name=roboflow_project, log_object=upload_log)
