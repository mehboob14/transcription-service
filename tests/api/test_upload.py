import io
import os

import fakeredis
import pytest

from app import ratelimit
from app.api import transcriptions


@pytest.fixture(autouse=True)
def fake_infra(monkeypatch):
    server = fakeredis.FakeServer()
    monkeypatch.setattr(
        ratelimit, "get_redis", lambda settings: fakeredis.FakeRedis(server=server)
    )
    queued = []
    monkeypatch.setattr(transcriptions, "enqueue_job", queued.append)
    return queued


def post(client, path_or_bytes, name="a.mp3", ctype="audio/mpeg", **data):
    content = path_or_bytes.read_bytes() if hasattr(path_or_bytes, "read_bytes") else path_or_bytes
    return client.post(
        "/api/v1/transcriptions", files={"file": (name, io.BytesIO(content), ctype)}, data=data
    )


def upload_files(settings):
    d = settings.data_dir / "uploads"
    return list(d.iterdir()) if d.exists() else []


@pytest.mark.parametrize(
    "name",
    ["tone.mp3", "tone.wav", "tone.m4a", "tone.flac", "tone.ogg", "tone.webm", "tone_audio.mp4"],
)
def test_valid_upload(client, audio_files, settings, fake_infra, name):
    r = post(client, audio_files[name], name=name)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "queued" and body["original_filename"] == name
    assert body["metadata"]["duration_seconds"] > 1
    assert fake_infra == [body["id"]]
    assert [p.name for p in upload_files(settings)] == [f"{body['id']}.bin"]


def test_options_parsed(client, audio_files):
    r = post(client, audio_files["tone.mp3"], word_timestamps="true", language="en")
    assert r.json()["options"] == {"word_timestamps": True, "language": "en"}


def test_missing_file_field(client, settings):
    r = client.post("/api/v1/transcriptions", data={"language": "en"}, files={"x": ("x", b"1")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert upload_files(settings) == []


def test_not_multipart(client):
    r = client.post("/api/v1/transcriptions", json={"a": 1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "data", [{"language": "english"}, {"language": "e1"}, {"word_timestamps": "maybe"}]
)
def test_invalid_options(client, audio_files, settings, data):
    r = post(client, audio_files["tone.mp3"], **data)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert upload_files(settings) == []


@pytest.mark.parametrize(
    "name,status,code",
    [
        ("empty.wav", 422, "EMPTY_FILE"),
        ("corrupt.mp3", 422, "CORRUPT_AUDIO"),
        ("video_only.mp4", 422, "NO_AUDIO_STREAM"),
        ("document.mp3", 415, "UNSUPPORTED_FORMAT"),
        ("archive.mp3", 415, "UNSUPPORTED_FORMAT"),
        ("playlist.mp3", 415, "UNSUPPORTED_FORMAT"),
        ("concat.mp3", 415, "UNSUPPORTED_FORMAT"),
        ("image.wav", 415, "UNSUPPORTED_FORMAT"),
    ],
)
def test_rejections_leave_nothing(client, audio_files, settings, fake_infra, name, status, code):
    r = post(client, audio_files[name], name=name, ctype="audio/mpeg")
    assert r.status_code == status and r.json()["error"]["code"] == code
    assert upload_files(settings) == [] and fake_infra == []
    assert client.app.state.session_factory().query(transcriptions.jobs.Job).count() == 0


def test_unsupported_message_lists_formats(client, audio_files):
    msg = post(client, audio_files["document.mp3"]).json()["error"]["message"]
    assert "MP3" in msg and "FLAC" in msg


def test_too_large_mid_stream(client, audio_files, settings):
    settings.max_upload_mb = 1
    r = post(client, os.urandom(2 * 1024 * 1024))
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert upload_files(settings) == []


def test_too_large_by_content_length(client, settings):
    settings.max_upload_mb = 1
    r = client.post(
        "/api/v1/transcriptions",
        content=b"x" * (3 * 1024 * 1024),
        headers={"content-type": "multipart/form-data; boundary=zz"},
    )
    assert r.status_code == 413


def test_duration_too_long(client, audio_files, settings):
    settings.max_duration_minutes = 0  # anything longer than 0 s
    r = post(client, audio_files["tone.mp3"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "DURATION_TOO_LONG"
    assert upload_files(settings) == []


def test_hostile_filename_and_lying_mime(client, audio_files, settings):
    r = post(
        client, audio_files["tone.wav"], name="../../etc/$(rm -rf).mp3;`id`", ctype="text/plain"
    )
    assert r.status_code == 202
    assert "/" not in r.json()["original_filename"]
    for p in upload_files(settings):
        assert p.resolve().is_relative_to(settings.data_dir.resolve())


def test_embedded_tags_ignored(client, audio_files, tmp_path):
    import subprocess

    out = tmp_path / "t.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(audio_files["tone.mp3"]),
         "-metadata", "title=<script>alert(1)</script>", "-c", "copy", str(out)],
        check=True,
    )  # fmt: skip
    body = post(client, out).json()
    assert "script" not in str(body) and set(body["metadata"]) >= {"format", "codec"}


def test_collection_only_allows_post(client):
    for method in ("get", "delete", "put"):
        r = getattr(client, method)("/api/v1/transcriptions")
        assert r.status_code == 405 and r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_upload_rate_limit(client, audio_files, settings):
    settings.rate_limit_uploads_per_hour = 2
    for _ in range(2):
        assert post(client, audio_files["tone.mp3"]).status_code == 202
    r = post(client, audio_files["tone.mp3"])
    assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers["retry-after"]) > 0
    msg = r.json()["error"]["message"]
    assert "2 uploads per hour" in msg and "minutes" in msg and "later" not in msg
    assert len(upload_files(settings)) == 2


def test_request_rate_limit_and_health_exempt(client, settings):
    settings.rate_limit_requests_per_minute = 3
    url = "/api/v1/transcriptions/00000000-0000-4000-8000-000000000000"
    codes = [client.get(url).status_code for _ in range(5)]
    assert codes[:3] == [404] * 3 and codes[3:] == [429] * 2
    assert client.get("/health").status_code in (200, 503)


def test_spoofed_forwarded_header_ignored(client, settings):
    settings.rate_limit_requests_per_minute = 1
    url = "/api/v1/transcriptions/00000000-0000-4000-8000-000000000000"
    assert client.get(url, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 404
    assert client.get(url, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429


def test_queue_full(client, audio_files, settings):
    from tests.helpers import make_job

    settings.max_active_jobs = 1
    make_job(client.app)
    r = post(client, audio_files["tone.mp3"])
    assert r.status_code == 503 and r.json()["error"]["code"] == "QUEUE_FULL"
    assert "retry-after" in r.headers and upload_files(settings) == []


def test_enqueue_failure_cleans_up(client, audio_files, settings, monkeypatch):
    def boom(_):
        raise ConnectionError("redis down")

    monkeypatch.setattr(transcriptions, "enqueue_job", boom)
    r = post(client, audio_files["tone.mp3"])
    assert r.status_code == 503 and upload_files(settings) == []
