import json

import pytest

from app import jobs
from app.models import JobStatus
from tests.helpers import make_job

TRANSCRIPT = {
    "text": "Hello world.",
    "language": "en",
    "model": "whisper-large-v3",
    "duration": 3730.0,
    "no_speech": False,
    "segments": [{"id": 0, "start": 3725.5, "end": 3727.25, "text": "Hello world."}],
    "words": [{"word": "Hello", "start": 3725.5, "end": 3726.0}],
}


def completed(app, filename="interview.mp3"):
    job = make_job(app, filename=filename, word_timestamps=True)
    with app.state.session_factory() as s:
        jobs.transition(s, job.id, JobStatus.QUEUED, JobStatus.PROCESSING)
        jobs.complete_job(s, job.id, TRANSCRIPT)
    return job


def test_result_completed(app, client):
    job = completed(app)
    r = client.get(f"/api/v1/transcriptions/{job.id}/result")
    assert r.status_code == 200
    assert r.json() == TRANSCRIPT


def test_result_not_ready_states(app, client):
    q = make_job(app)
    r = client.get(f"/api/v1/transcriptions/{q.id}/result")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESULT_NOT_READY"
    assert r.json()["error"]["details"]["status"] == "queued"
    f = make_job(app)
    with app.state.session_factory() as s:
        jobs.fail_job(s, f.id, JobStatus.QUEUED, code="PROVIDER_REJECTED", message="m", retryable=False)
    r = client.get(f"/api/v1/transcriptions/{f.id}/result")
    assert r.status_code == 409 and r.json()["error"]["details"]["error"]["code"] == "PROVIDER_REJECTED"
    assert client.get(f"/api/v1/transcriptions/{f.id}/download?format=txt").status_code == 409


@pytest.mark.parametrize(
    "fmt,ctype",
    [("txt", "text/plain"), ("json", "application/json"),
     ("srt", "application/x-subrip"), ("vtt", "text/vtt")],
)  # fmt: skip
def test_download_formats(app, client, fmt, ctype):
    job = completed(app)
    r = client.get(f"/api/v1/transcriptions/{job.id}/download?format={fmt}")
    assert r.status_code == 200
    assert r.headers["content-type"] == f"{ctype}; charset=utf-8"
    assert f'filename="interview.{fmt}"' in r.headers["content-disposition"]
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_srt_content_and_json_round_trip(app, client):
    job = completed(app)
    srt_body = client.get(f"/api/v1/transcriptions/{job.id}/download?format=srt").text
    assert "01:02:05,500 --> 01:02:07,250" in srt_body
    d = json.loads(client.get(f"/api/v1/transcriptions/{job.id}/download?format=json").text)
    assert d["words"] and d["metadata"]["format"] == "wav" and d["job_id"] == job.id


def test_unknown_format_and_missing_format(app, client):
    job = completed(app)
    r = client.get(f"/api/v1/transcriptions/{job.id}/download?format=docx")
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "txt" in r.json()["error"]["details"]["fields"][0]["message"]
    assert client.get(f"/api/v1/transcriptions/{job.id}/download").status_code == 422


def test_header_injection_filename(app, client):
    job = completed(app, filename='a"\r\nSet-Cookie: x=1.mp3')
    r = client.get(f"/api/v1/transcriptions/{job.id}/download?format=txt")
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert "\n" not in r.headers["content-disposition"]


def test_unknown_job_download(client):
    r = client.get("/api/v1/transcriptions/00000000-0000-4000-8000-000000000000/download?format=txt")
    assert r.status_code == 404
