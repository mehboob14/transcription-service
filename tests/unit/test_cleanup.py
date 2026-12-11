import os
import time
from datetime import timedelta

from app import cleanup, jobs, storage
from app.models import JobStatus, utcnow
from tests.helpers import make_job


def put_audio(settings, job):
    storage.upload_path(settings, "0" * 32)
    p = storage.upload_file(settings, job.id)
    p.write_bytes(b"x")
    return p


def set_times(app, job, **fields):
    with app.state.session_factory() as s:
        j = jobs.get_job(s, job.id)
        for k, v in fields.items():
            setattr(j, k, v)
        s.commit()


def run(app, settings, **kw):
    return cleanup.run_cleanup(settings, app.state.session_factory, **kw)


def test_failed_audio_deleted_after_24h_only(app, settings):
    job = make_job(app)
    p = put_audio(settings, job)
    with app.state.session_factory() as s:
        jobs.fail_job(s, job.id, JobStatus.QUEUED, code="X", message="m", retryable=True)
    now = utcnow()
    run(app, settings, now=now + timedelta(hours=23))
    assert p.exists()
    assert run(app, settings, now=now + timedelta(hours=25))["audio"] == 1
    assert not p.exists()
    with app.state.session_factory() as s:
        assert jobs.get_job(s, job.id).audio_present is False


def test_expired_jobs_purged_with_files(app, settings):
    old, fresh = make_job(app), make_job(app)
    p_old, p_fresh = put_audio(settings, old), put_audio(settings, fresh)
    tmp = storage.temp_dir(settings, old.id)
    set_times(app, old, created_at=utcnow() - timedelta(days=8))
    assert run(app, settings)["jobs"] == 1
    assert not p_old.exists() and not tmp.exists() and p_fresh.exists()
    with app.state.session_factory() as s:
        assert jobs.get_job(s, old.id) is None and jobs.get_job(s, fresh.id) is not None


def test_stuck_processing_job_failed(app, settings):
    job = make_job(app)
    with app.state.session_factory() as s:
        jobs.transition(s, job.id, JobStatus.QUEUED, JobStatus.PROCESSING)
    late = timedelta(minutes=settings.processing_timeout_minutes + 10)
    set_times(app, job, started_at=utcnow() - late)
    assert run(app, settings)["stuck"] == 1
    with app.state.session_factory() as s:
        j = jobs.get_job(s, job.id)
        assert j.status == JobStatus.FAILED and j.error["code"] == "PROCESSING_TIMEOUT"


def test_orphans_removed_only_when_old(app, settings):
    storage.upload_path(settings, "0" * 32)
    up = storage.confined(settings, "uploads")
    old_file, new_file = up / ("a" * 32 + ".bin"), up / ("b" * 32 + ".bin")
    old_file.write_bytes(b"x")
    new_file.write_bytes(b"x")
    stale = time.time() - 7200
    os.utime(old_file, (stale, stale))
    old_dir = storage.temp_dir(settings, "11111111-1111-4111-8111-111111111111")
    os.utime(old_dir, (stale, stale))
    assert run(app, settings)["orphans"] == 2
    assert not old_file.exists() and new_file.exists() and not old_dir.exists()
