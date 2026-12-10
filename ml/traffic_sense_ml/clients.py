"""
MODULE: clients.py

Purpose:
    Clients for MinIO and Roboflow, created on first use (never at import time).

    Importing a step module therefore never needs credentials or a network; that
    keeps the unit tests and ZenML's pipeline compilation fast and offline.

Responsibilities:
    - Return the shared MinIO client (built once, then cached)
      (minio_client).
    - Return the bucket shared with the inference service
      (MINIO_BUCKET_NAME) (bucket_name).
    - Return True when an object exists in the bucket (object_exists).
    - Return a Roboflow project handle (roboflow_project).
"""

from functools import lru_cache

from minio import Minio
from minio.error import S3Error

from traffic_sense_ml.settings import minio_settings, roboflow_settings


@lru_cache(maxsize=1)
def minio_client() -> Minio:
    """
    Purpose:
        Return the shared MinIO client (built once, then cached).

    Inputs:
        None.

    Process:
        1. Read the MinIO settings.
        2. Build and return a Minio client with them.

    Output:
        The shared MinIO client (built once, then cached).
    """
    s = minio_settings()
    return Minio(s.endpoint, access_key=s.access_key, secret_key=s.secret_key, secure=s.secure)


def bucket_name() -> str:
    """
    Purpose:
        Return the bucket shared with the inference service (MINIO_BUCKET_NAME).

    Inputs:
        None.

    Process:
        1. Return the bucket from the MinIO settings.

    Output:
        The bucket shared with the inference service (MINIO_BUCKET_NAME).
    """
    return minio_settings().bucket


def object_exists(object_name: str) -> bool:
    """
    Purpose:
        Return True when an object exists in the bucket.

    Inputs:
        object_name:
            Full object name, e.g. "datasets/helmet/v3.zip".

    Process:
        1. Ask MinIO for the object's metadata (stat_object).
        2. Return True if it answers, False for NoSuchKey/NoSuchObject.
        3. Re-raise any other error.

    Output:
        True when an object exists in the bucket.

        Errors:
            S3Error: For any error other than "not found" (e.g. bad credentials).
    """
    try:
        minio_client().stat_object(bucket_name(), object_name)
        return True
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchObject"):
            return False
        raise


def roboflow_project(project_name: str):
    """
    Purpose:
        Return a Roboflow project handle.

        The SDK is imported here, not at the top, because it is slow to import.

    Inputs:
        project_name:
            The Roboflow project, e.g. "helmet-detection".

    Process:
        1. Import the Roboflow SDK (only when needed).
        2. Sign in with the API key and open the workspace.
        3. Return the named project.

    Output:
        A Roboflow project handle.
    """
    from roboflow import Roboflow

    s = roboflow_settings()
    return Roboflow(api_key=s.api_key).workspace(s.workspace).project(project_name)
