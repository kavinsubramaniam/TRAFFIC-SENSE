"""
MODULE: settings.py

Purpose:
    Paths and environment settings, read once from the repo-root .env.

    Secrets and endpoints come from the environment. Everything that describes
    *what* to run (projects, versions, hyperparameters) lives in ml/configs/*.yaml.

Responsibilities:
    - Return an environment variable, failing clearly when it is missing
      (require_env).
    - MinIO connection settings (from MINIO_* variables) (MinioSettings).
    - Roboflow credentials (from ROBOFLOW_* variables) (RoboflowSettings).
    - Return the MinIO settings (read once, then cached) (minio_settings).
    - Return the Roboflow settings (read once, then cached)
      (roboflow_settings).
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ML_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_ROOT.parent
OUTPUTS_DIR = ML_ROOT / "outputs"  # git-ignored: datasets, training runs, exports
# Where --deploy copies exported models; the inference service loads them from here.
TRITON_MODEL_REPO = REPO_ROOT / "services" / "inference_service" / "pipeline" / "triton" / "model_repository"

load_dotenv(REPO_ROOT / ".env")


def require_env(name: str) -> str:
    """
    Purpose:
        Return an environment variable, failing clearly when it is missing.

    Inputs:
        name:
            The variable name.

    Process:
        1. Read the variable from the environment.
        2. Raise RuntimeError if it is missing or empty, otherwise return it.

    Output:
        An environment variable, failing clearly when it is missing.

        Errors:
            RuntimeError: When it is unset or empty.
    """
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set (see ml/README.md)")
    return value


@dataclass(frozen=True)
class MinioSettings:
    """
    Purpose:
        MinIO connection settings (from MINIO_* variables).

    Attributes:
        endpoint:
            host:port, e.g. "localhost:9000".

        access_key:
            MinIO user.

        secret_key:
            MinIO password.

        secure:
            Use HTTPS.

        bucket:
            The bucket shared with the inference service.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by minio_settings() each time a MinIO client is needed, read
        once to build the client, then discarded. Frozen, so it cannot change
        after creation.
    """
    endpoint: str
    access_key: str
    secret_key: str
    secure: bool
    bucket: str


@dataclass(frozen=True)
class RoboflowSettings:
    """
    Purpose:
        Roboflow credentials (from ROBOFLOW_* variables).

    Attributes:
        api_key:
            The account's API key.

        workspace:
            The workspace that holds the projects.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by roboflow_settings() each time a Roboflow project is opened,
        read once, then discarded. Frozen, so it cannot change after creation.
    """
    api_key: str
    workspace: str


@lru_cache(maxsize=1)
def minio_settings() -> MinioSettings:
    """
    Purpose:
        Return the MinIO settings (read once, then cached).

    Inputs:
        None.

    Process:
        1. Read the required MINIO_* variables (raise if any is missing).
        2. Read MINIO_SECURE (false by default).
        3. Return them as MinioSettings.

    Output:
        The MinIO settings (read once, then cached).
    """
    return MinioSettings(
        endpoint=require_env("MINIO_ENDPOINT"),
        access_key=require_env("MINIO_ACCESS_KEY"),
        secret_key=require_env("MINIO_SECRET_KEY"),
        secure=os.getenv("MINIO_SECURE", "false").lower() == "true",
        bucket=require_env("MINIO_BUCKET_NAME"),
    )


@lru_cache(maxsize=1)
def roboflow_settings() -> RoboflowSettings:
    """
    Purpose:
        Return the Roboflow settings (read once, then cached).

    Inputs:
        None.

    Process:
        1. Read ROBOFLOW_API_KEY and ROBOFLOW_WORKSPACE_NAME (raise if
           missing).
        2. Return them as RoboflowSettings.

    Output:
        The Roboflow settings (read once, then cached).
    """
    return RoboflowSettings(
        api_key=require_env("ROBOFLOW_API_KEY"),
        workspace=require_env("ROBOFLOW_WORKSPACE_NAME"),
    )
