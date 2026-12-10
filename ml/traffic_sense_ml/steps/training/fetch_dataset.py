"""
MODULE: fetch_dataset.py

Purpose:
    Step 1 of training: get a labelled dataset version onto local disk.

    Lookup order, cheapest first:

        1. ml/outputs/datasets/<project>-<version>/   (already unpacked locally)
        2. MinIO datasets/<project>-<version>.zip     (team cache, pinned version)
        3. Roboflow export, which is then zipped and cached in MinIO

    The MinIO cache means training never depends on Roboflow being reachable
    once a version has been fetched by anyone.

Responsibilities:
    - Return "<project>-<version>", the folder and zip name of a dataset
      (dataset_name).
    - Return the dataset zip's object name in MinIO (dataset_object_name).
    - Export the version from Roboflow in YOLO format and cache the zip in
      MinIO (cache_from_roboflow).
    - Return the local folder of a dataset version, fetching it if needed
      (ZenML step) (fetch_dataset).
"""

import logging
import shutil
from pathlib import Path

from zenml import step

from traffic_sense_ml.clients import bucket_name, minio_client, object_exists, roboflow_project
from traffic_sense_ml.settings import OUTPUTS_DIR
from traffic_sense_ml.workspace import temp_workdir

logger = logging.getLogger(__name__)

DATASETS_DIR = OUTPUTS_DIR / "datasets"  # git-ignored


def dataset_name(project: str, version: int) -> str:
    """
    Purpose:
        Return "<project>-<version>", the folder and zip name of a dataset.

    Inputs:
        project:
            Roboflow project name.

        version:
            Dataset version number.

    Process:
        1. Return "<project>-<version>".

    Output:
        "<project>-<version>", the folder and zip name of a dataset.
    """
    return f"{project}-{version}"


def dataset_object_name(project: str, version: int) -> str:
    """
    Purpose:
        Return the dataset zip's object name in MinIO.

    Inputs:
        project:
            Roboflow project name.

        version:
            Dataset version number.

    Process:
        1. Return "datasets/<project>-<version>.zip".

    Output:
        The dataset zip's object name in MinIO.
    """
    return f"datasets/{dataset_name(project, version)}.zip"


def cache_from_roboflow(project: str, version: int, workdir: Path) -> None:
    """
    Purpose:
        Export the version from Roboflow in YOLO format and cache the zip in MinIO.

    Inputs:
        project:
            The Roboflow project.

        version:
            The dataset version number.

        workdir:
            Temp folder for the download and the zip.

    Process:
        1. Download the version from Roboflow in YOLOv8 format into the work
           folder.
        2. Zip it.
        3. Upload the zip to MinIO under datasets/.

    Output:
        None.
    """
    name = dataset_name(project, version)
    logger.info("Downloading %s from Roboflow", name)
    roboflow_project(project).version(version).download("yolov8", location=str(workdir / name))
    # Archive layout: <name>/data.yaml, <name>/train/..., same as the existing cached zips.
    archive = shutil.make_archive(str(workdir / name), "zip", root_dir=workdir, base_dir=name)
    minio_client().fput_object(bucket_name(), dataset_object_name(project, version), archive)
    logger.info("Cached %s in MinIO", dataset_object_name(project, version))


@step(enable_cache=False)
def fetch_dataset(project: str, version: int) -> str:
    """
    Purpose:
        Return the local folder of a dataset version, fetching it if needed
        (ZenML step).

    Inputs:
        project:
            The Roboflow project.

        version:
            The dataset version number.

    Process:
        1. Return the local copy if data.yaml already exists.
        2. Otherwise, in a temp folder: cache the dataset from Roboflow if
           MinIO lacks it, then download and unzip it into DATASETS_DIR.
        3. Raise if the archive had no data.yaml; return the dataset path.

    Output:
        The folder containing data.yaml (what Ultralytics trains from).

        Errors:
            FileNotFoundError: When the zip doesn't contain <name>/data.yaml.
    """
    target = DATASETS_DIR / dataset_name(project, version)
    if (target / "data.yaml").exists():
        logger.info("Using local dataset %s", target)
        return str(target)

    object_name = dataset_object_name(project, version)
    with temp_workdir() as workdir:
        if not object_exists(object_name):
            cache_from_roboflow(project, version, workdir)
        zip_path = workdir / "dataset.zip"
        minio_client().fget_object(bucket_name(), object_name, str(zip_path))
        DATASETS_DIR.mkdir(parents=True, exist_ok=True)
        # The zip comes from our own bucket; shutil's zip unpacker also skips
        # entries with absolute paths or "..", so it can't write outside DATASETS_DIR.
        shutil.unpack_archive(zip_path, DATASETS_DIR)

    if not (target / "data.yaml").exists():
        raise FileNotFoundError(f"{object_name} did not contain {target.name}/data.yaml")
    logger.info("Dataset ready at %s", target)
    return str(target)
