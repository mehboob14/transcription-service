import fakeredis
import pytest

from app import jobs, ratelimit, storage
from app.api import transcriptions
from app.models import JobStatus
from tests.helpers import make_job


@pytest.fixture(autouse=True)
def infra(monkeypatch):
    server = fakeredis.FakeServer()
    monkeypatch.setattr(ratelimit, "get_redis", lambda s: fakeredis.FakeRedis(server=server))
    queued = []
    monkeypatch.setattr(transcriptions, "enqueue_job", queued.append)
    return queued


def failed(app, settings, code="PROVIDER_UNAVAILABLE", retryable=True, audio=True):
    job = make_job(app)
    if audio:
        storage.upload_path(settings, "0" * 32)
        storage.upload_file(settings, job.id).write_bytes(b"x")
    with app.state.session_factory() as s:
        jobs.fail_job(s, job.id, JobStatus.QUEUED, code=code, message="m", retryable=retryable)
        if not audio:
            j = jobs.get_job(s, job.id)
            j.audio_present = False
            s.commit()
    return job


def test_retry_after_outage(app, client, settings, infra):
    job = failed(app, settings)
    r = client.post(f"/api/v1/transcriptions/{job.id}/retry")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued" and body["attempt"] == 2 and body["error"] is None
    assert infra == [job.id]


def test_retry_non_retryable(app, client, settings):
    job = failed(app, settings, "AUDIO_PROCESSING_FAILED", False)
    r = client.post(f"/api/v1/transcriptions/{job.id}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RETRY_NOT_POSSIBLE"


def test_retry_audio_gone(app, client, settings):
    job = failed(app, settings, audio=False)
    r = client.post(f"/api/v1/transcriptions/{job.id}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RETRY_NOT_POSSIBLE"
    assert "no longer available" in r.json()["error"]["message"]


@pytest.mark.parametrize("status", [JobStatus.QUEUED, JobStatus.PROCESSING, JobStatus.COMPLETED])
def test_retry_wrong_state(app, client, status):
    job = make_job(app)
    with app.state.session_factory() as s:
        if status != JobStatus.QUEUED:
            jobs.transition(s, job.id, JobStatus.QUEUED, JobStatus.PROCESSING)
        if status == JobStatus.COMPLETED:
            jobs.complete_job(s, job.id, {"text": ""})
    r = client.post(f"/api/v1/transcriptions/{job.id}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_JOB_STATE"
    with app.state.session_factory() as s:
        assert jobs.get_job(s, job.id).status == status


def test_retry_unknown_job_and_rate_limited(app, client, settings):
    unknown = "/api/v1/transcriptions/00000000-0000-4000-8000-000000000000/retry"
    assert client.post(unknown).status_code == 404
    settings.rate_limit_requests_per_minute = 1
    job = failed(app, settings)
    client.post(f"/api/v1/transcriptions/{job.id}/retry")
    assert client.post(f"/api/v1/transcriptions/{job.id}/retry").status_code == 429


def test_enqueue_failure_restores_failed_state(app, client, settings, monkeypatch):
    def boom(_):
        raise ConnectionError

    monkeypatch.setattr(transcriptions, "enqueue_job", boom)
    job = failed(app, settings)
    assert client.post(f"/api/v1/transcriptions/{job.id}/retry").status_code == 503
    with app.state.session_factory() as s:
        j = jobs.get_job(s, job.id)
        assert j.status == JobStatus.FAILED and j.error["retryable"] is True
