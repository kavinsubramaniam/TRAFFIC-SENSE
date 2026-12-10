"""
MODULE: index_videos.py

Purpose:
    Step 1 of ingestion: find the source videos selected for labelling.

    Videos are selected by a MinIO object tag (e.g. data_category=self), so the
    team chooses which videos get labelled without moving files around.

Responsibilities:
    - Return the object names under prefix tagged tag_key=tag_value (ZenML
      step) (index_videos).
"""

import logging

from zenml import step

from traffic_sense_ml.clients import bucket_name, minio_client

logger = logging.getLogger(__name__)


@step(enable_cache=False)
def index_videos(prefix: str, tag_key: str, tag_value: str) -> list[str]:
    """
    Purpose:
        Return the object names under prefix tagged tag_key=tag_value (ZenML step).

    Inputs:
        prefix:
            Folder holding the source videos.

        tag_key:
            The object tag to check.

        tag_value:
            The value that selects a video.

    Process:
        1. List every object under the prefix.
        2. Read each object's tags and keep those where tag_key equals
           tag_value.
        3. Return the matching object names.

    Output:
        The object names under prefix tagged tag_key=tag_value (ZenML step).
    """
    client, bucket = minio_client(), bucket_name()
    videos = []
    for obj in client.list_objects(bucket, prefix=prefix, recursive=True):
        tags = client.get_object_tags(bucket, obj.object_name)
        if tags is not None and tags.get(tag_key) == tag_value:
            videos.append(obj.object_name)
    logger.info("Found %d videos under '%s' tagged %s=%s", len(videos), prefix, tag_key, tag_value)
    return videos
