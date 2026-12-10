"""
MODULE: workspace.py

Purpose:
    Scratch directories for pipeline steps.

    Each call gets its own fresh directory, removed when the `with` block ends,
    so steps can't delete each other's files.

Responsibilities:
    - Create a private temporary directory and delete it afterwards
      (temp_workdir).
"""

import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def temp_workdir(prefix: str = "traffic-sense-ml-") -> Iterator[Path]:
    """
    Purpose:
        Create a private temporary directory and delete it afterwards.

    Inputs:
        prefix:
            Start of the directory name (helps when debugging /tmp).

    Process:
        1. Create a new temporary folder with the prefix.
        2. Yield its path.
        3. Delete it and everything in it, even if the caller raised.

    Output:
        Yields The directory's path; it and its contents are removed on exit, even
        after an error.
    """
    path = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
