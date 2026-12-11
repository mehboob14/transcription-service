"""The only module that knows where files live under DATA_DIR.

Every path is built from a server-generated id and checked to stay inside DATA_DIR;
client-supplied text never reaches a path.
"""

import os
import re
import shutil
import uuid
from pathlib import Path

from app.config import Settings

_SAFE_ID = re.compile(r"^[0-9a-f]{32}$")


def ensure_data_dir(settings: Settings) -> Path:
    settings.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return settings.data_dir


def db_path(settings: Settings) -> Path:
    return ensure_data_dir(settings) / "app.db"


def confined(settings: Settings, *parts: str) -> Path:
    root = ensure_data_dir(settings).resolve()
    path = root.joinpath(*parts).resolve()
    if not path.is_relative_to(root):
        raise ValueError("path escapes the data directory")
    return path


def new_upload_id() -> str:
    return uuid.uuid4().hex


def upload_path(settings: Settings, upload_id: str) -> Path:
    if not _SAFE_ID.match(upload_id):
        raise ValueError("invalid upload id")
    directory = confined(settings, "uploads")
    directory.mkdir(mode=0o700, exist_ok=True)
    return confined(settings, "uploads", f"{upload_id}.bin")


def open_new_file(path: Path):
    """Create-exclusive, owner-only (0600) binary file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "wb")


def delete_file(path: Path) -> None:
    path.unlink(missing_ok=True)


def upload_file(settings: Settings, job_id: str) -> Path:
    """The stored upload of a job (named by the job id, which is a server-generated UUID)."""
    return confined(settings, "uploads", f"{uuid.UUID(job_id)}.bin")


def temp_dir(settings: Settings, job_id: str) -> Path:
    path = confined(settings, "tmp", str(uuid.UUID(job_id)))
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
