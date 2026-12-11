import os

import pytest

from app import storage
from app.security import sanitize_filename


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("../../etc/passwd.mp3", "passwd.mp3"),
        ("/etc/passwd", "passwd"),
        (r"C:\Windows\evil.wav", "evil.wav"),
        ("%2e%2e%2fsecret.mp3", "secret.mp3"),
        ("%2e%2e", "audio"),
        ("a\x00b.mp3", "ab.mp3"),
        ("a\r\nX-Evil: 1.mp3", "aX-Evil: 1.mp3"),
        ("", "audio"),
        (None, "audio"),
        ("...", "audio"),
        ("talk.mp3", "talk.mp3"),
    ],
)
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_long_name():
    assert len(sanitize_filename("a" * 300 + ".mp3")) <= 255


def test_confined_rejects_escape(settings):
    with pytest.raises(ValueError):
        storage.confined(settings, "..", "x")
    with pytest.raises(ValueError):
        storage.confined(settings, "/etc/passwd")


def test_upload_path_rejects_unsafe_id(settings):
    with pytest.raises(ValueError):
        storage.upload_path(settings, "../evil")


def test_files_are_owner_only(settings):
    p = storage.upload_path(settings, storage.new_upload_id())
    with storage.open_new_file(p) as f:
        f.write(b"x")
    assert p.parent.parent == settings.data_dir.resolve()
    if os.name != "nt":  # Windows has no POSIX modes; the container run covers this
        assert p.stat().st_mode & 0o777 == 0o600
    storage.delete_file(p)
    assert not p.exists()
    storage.delete_file(p)  # idempotent
