"""
MODULE: upload_frames.py

Purpose:
    Step 3 of ingestion: upload new frames to Roboflow for labelling.

    An upload log (CSV in MinIO) records every uploaded frame by its full object
    name, so re-running the pipeline never uploads the same frame twice.

Responsibilities:
    - Read the upload log from MinIO, or start an empty one
      (load_upload_log).
    - Write the upload log back to MinIO as CSV (save_upload_log).
    - Return the frames not uploaded before, in order, without duplicates
      (new_frames).
    - Upload the frames not yet in the log to Roboflow (ZenML step)
      (upload_frames).
"""

import csv
import io
import logging
from datetime import datetime, timezone
from pathlib import PurePosixPath

from zenml import step

from traffic_sense_ml.clients import bucket_name, minio_client, object_exists, roboflow_project
from traffic_sense_ml.workspace import temp_workdir

logger = logging.getLogger(__name__)

LOG_COLUMNS = ["file_name", "upload_time"]  # file_name = full MinIO object name

# One log row: {"file_name": ..., "upload_time": ...}. The csv module is enough
# for a two-column log, so the pipeline needs no pandas.
LogRow = dict[str, str]


def load_upload_log(log_object: str) -> list[LogRow]:
    """
    Purpose:
        Read the upload log from MinIO, or start an empty one.

    Inputs:
        log_object:
            The CSV's object name.

    Process:
        1. Return an empty log if the object does not exist yet.
        2. Otherwise download it and read it with csv.DictReader.
        3. Close the response and return the rows, keeping only the
           LOG_COLUMNS keys.

    Output:
        The log as a list of rows (dicts with the LOG_COLUMNS keys; extra
        columns are dropped).
    """
    if not object_exists(log_object):
        logger.info("No upload log at %s yet; starting a new one", log_object)
        return []
    response = minio_client().get_object(bucket_name(), log_object)
    try:
        text = response.read().decode()
    finally:
        response.close()
        response.release_conn()
    return [{c: row.get(c, "") for c in LOG_COLUMNS} for row in csv.DictReader(io.StringIO(text))]


def save_upload_log(log: list[LogRow], log_object: str) -> None:
    """
    Purpose:
        Write the upload log back to MinIO as CSV.

    Inputs:
        log:
            The full upload log (one dict per row).

        log_object:
            MinIO object name to write.

    Process:
        1. Write a header and the rows as CSV bytes (csv.DictWriter).
        2. Upload them to MinIO as text/csv, replacing the old log.

    Output:
        None.
    """
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=LOG_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(log)
    data = buffer.getvalue().encode()
    minio_client().put_object(bucket_name(), log_object, io.BytesIO(data), len(data), content_type="text/csv")


def new_frames(frame_paths: list[str], log: list[LogRow]) -> list[str]:
    """
    Purpose:
        Return the frames not uploaded before, in order, without duplicates.

    Inputs:
        frame_paths:
            Frames from extract_frames.

        log:
            The upload log.

    Process:
        1. Collect the file names already in the log.
        2. Return the other frames, without duplicates, in their original
           order.

    Output:
        The frames not uploaded before, in order, without duplicates.
    """
    done = {row["file_name"] for row in log}
    return list(dict.fromkeys(p for p in frame_paths if p not in done))


@step(enable_cache=False)
def upload_frames(frame_paths: list[str], roboflow_project_name: str, log_object: str) -> int:
    """
    Purpose:
        Upload the frames not yet in the log to Roboflow (ZenML step).

        Each frame is downloaded to a temp folder, uploaded, and deleted again.

    Inputs:
        frame_paths:
            Frames from extract_frames.

        roboflow_project_name:
            The labelling project.

        log_object:
            The upload log's object name.

    Process:
        1. Load the log and work out which frames are new (return 0 if none).
        2. For each new frame: download it to a temp folder, upload it to
           Roboflow and record it.
        3. Always save the log with whatever was uploaded, even if an upload
           failed.
        4. Return how many frames were uploaded.

    Output:
        How many frames were uploaded.
    """
    log = load_upload_log(log_object)
    pending = new_frames(frame_paths, log)
    logger.info("%d frames, %d new to upload", len(frame_paths), len(pending))
    if not pending:
        return 0

    project = roboflow_project(roboflow_project_name)
    client, bucket = minio_client(), bucket_name()
    uploaded = []
    try:
        with temp_workdir() as workdir:
            for object_name in pending:
                local = workdir / PurePosixPath(object_name).name
                client.fget_object(bucket, object_name, str(local))
                project.upload(str(local), file_name=local.name)
                uploaded.append({"file_name": object_name, "upload_time": datetime.now(timezone.utc).isoformat()})
                local.unlink()
    finally:
        # Save progress even if an upload fails halfway, so the rerun resumes.
        if uploaded:
            save_upload_log(log + uploaded, log_object)
        logger.info("Uploaded %d frames to Roboflow project %s", len(uploaded), roboflow_project_name)
    return len(uploaded)
