import itertools
import uuid

import pytest

from app import jobs
from app.jobs import ALLOWED_TRANSITIONS, InvalidTransition
from app.models import Job, JobStatus
from tests.helpers import META

S = JobStatus


@pytest.fixture
def session(app):
    with app.state.session_factory() as s:
        yield s


def _job_in(session, status):
    job = jobs.create_job(session, filename="a.wav", audio_metadata=META)
    session.query(Job).filter_by(id=job.id).update({"status": status})
    session.commit()
    return job.id


def test_job_ids_are_uuid4(session):
    job = jobs.create_job(session, filename="a.wav", audio_metadata=META)
    assert uuid.UUID(job.id).version == 4
    assert job.status == S.QUEUED and job.attempt == 1


@pytest.mark.parametrize(
    ("old", "new"), list(itertools.product(list(S), list(S)))
)
def test_every_transition(session, old, new):
    job_id = _job_in(session, old)
    if new in ALLOWED_TRANSITIONS[old]:
        assert jobs.transition(session, job_id, old, new) is True
        assert jobs.get_job(session, job_id).status == new
    else:
        with pytest.raises(InvalidTransition):
            jobs.transition(session, job_id, old, new)
        session.expire_all()
        assert jobs.get_job(session, job_id).status == old


def test_conditional_update_loses_race(session):
    job_id = _job_in(session, S.QUEUED)
    assert jobs.transition(session, job_id, S.QUEUED, S.PROCESSING) is True
    # a duplicate delivery tries the same move again
    assert jobs.transition(session, job_id, S.QUEUED, S.PROCESSING) is False


def test_timestamps_and_fields(session):
    job_id = _job_in(session, S.QUEUED)
    jobs.transition(session, job_id, S.QUEUED, S.PROCESSING)
    j = jobs.get_job(session, job_id)
    assert j.started_at is not None and j.stage == "preparing"
    assert j.started_at.tzinfo is not None
    assert jobs.complete_job(session, job_id, {"text": "hi"}) is True
    session.expire_all()
    j = jobs.get_job(session, job_id)
    assert j.completed_at is not None and j.percent == 100 and j.transcript == {"text": "hi"}


def test_fail_and_retry_reset_state(session):
    job_id = _job_in(session, S.PROCESSING)
    jobs.fail_job(
        session, job_id, S.PROCESSING, code="PROVIDER_UNAVAILABLE", message="m", retryable=True
    )
    session.expire_all()
    j = jobs.get_job(session, job_id)
    assert j.status == S.FAILED and j.failed_at and j.error["retryable"] is True
    jobs.transition(session, job_id, S.FAILED, S.QUEUED, attempt=j.attempt + 1)
    session.expire_all()
    j = jobs.get_job(session, job_id)
    assert j.status == S.QUEUED and j.error is None and j.attempt == 2 and j.failed_at is None


def test_progress_never_decreases(session):
    job_id = _job_in(session, S.QUEUED)
    jobs.transition(session, job_id, S.QUEUED, S.PROCESSING)
    jobs.update_progress(session, job_id, stage="transcribing", chunks_total=6, percent=50)
    jobs.update_progress(session, job_id, stage="transcribing", chunks_completed=3, percent=30)
    session.expire_all()
    j = jobs.get_job(session, job_id)
    assert (j.percent, j.chunks_completed, j.chunks_total) == (50, 3, 6)


def test_count_active(session):
    _job_in(session, S.QUEUED)
    _job_in(session, S.PROCESSING)
    _job_in(session, S.COMPLETED)
    _job_in(session, S.FAILED)
    assert jobs.count_active(session) == 2
