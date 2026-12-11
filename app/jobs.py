"""Job service: creation, the status state machine, progress. All status changes go through here."""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Job, JobStatus, utcnow

S = JobStatus

ALLOWED_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    S.QUEUED: {S.PROCESSING, S.FAILED},
    S.PROCESSING: {S.COMPLETED, S.FAILED},
    S.FAILED: {S.QUEUED},  # user retry
    S.COMPLETED: set(),  # final
}

ACTIVE_STATUSES = (S.QUEUED, S.PROCESSING)


class InvalidTransition(ValueError):
    pass


def create_job(
    session: Session,
    *,
    filename: str,
    audio_metadata: dict,
    word_timestamps: bool = False,
    language: str | None = None,
) -> Job:
    job = Job(
        id=str(uuid.uuid4()),  # UUID v4: 122 random bits, the job's only access key
        status=S.QUEUED,
        original_filename=filename,
        audio_metadata=audio_metadata,
        word_timestamps=word_timestamps,
        language=language,
    )
    session.add(job)
    session.commit()
    return job


def get_job(session: Session, job_id: str) -> Job | None:
    return session.get(Job, job_id)


def transition(
    session: Session, job_id: str, expected: JobStatus, new: JobStatus, **fields
) -> bool:
    """Move a job from `expected` to `new`.

    Raises InvalidTransition for a forbidden move. Returns False if the job was not in the
    expected state any more (another worker/request got there first); the update is conditional,
    so a duplicate delivery cannot process a job twice.
    """
    if new not in ALLOWED_TRANSITIONS[expected]:
        raise InvalidTransition(f"{expected.value} -> {new.value} is not allowed")

    now: datetime = utcnow()
    values: dict = dict(fields)
    values["status"] = new
    if new is S.PROCESSING:
        values.update(started_at=now, stage="preparing", percent=0, chunks_completed=0)
    elif new is S.COMPLETED:
        values.update(completed_at=now, stage=None, percent=100, error=None)
    elif new is S.FAILED:
        values.update(failed_at=now, stage=None)
    elif new is S.QUEUED:  # retry
        values.update(
            error=None, started_at=None, failed_at=None, stage=None, percent=0, chunks_completed=0
        )

    result = session.execute(
        update(Job).where(Job.id == job_id, Job.status == expected).values(**values)
    )
    session.commit()
    return result.rowcount == 1


def update_progress(
    session: Session,
    job_id: str,
    *,
    stage: str,
    chunks_completed: int | None = None,
    chunks_total: int | None = None,
    percent: int | None = None,
) -> None:
    """Progress only moves forward within an attempt."""
    values: dict = {"stage": stage}
    if chunks_completed is not None:
        values["chunks_completed"] = chunks_completed
    if chunks_total is not None:
        values["chunks_total"] = chunks_total
    if percent is not None:
        values["percent"] = func.max(Job.percent, min(100, max(0, percent)))
    session.execute(
        update(Job).where(Job.id == job_id, Job.status == S.PROCESSING).values(**values)
    )
    session.commit()


def fail_job(
    session: Session,
    job_id: str,
    expected: JobStatus,
    *,
    code: str,
    message: str,
    retryable: bool,
) -> bool:
    error = {"code": code, "message": message, "retryable": retryable}
    return transition(session, job_id, expected, S.FAILED, error=error)


def complete_job(session: Session, job_id: str, transcript: dict) -> bool:
    return transition(session, job_id, S.PROCESSING, S.COMPLETED, transcript=transcript)


def count_active(session: Session) -> int:
    return session.scalar(
        select(func.count()).select_from(Job).where(Job.status.in_(ACTIVE_STATUSES))
    )
