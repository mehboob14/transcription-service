"""Hourly retention cleanup: expired audio, expired jobs, stuck jobs, orphaned files."""

import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import select

from app import jobs, storage
from app.config import Settings
from app.errors import ErrorCode
from app.models import Job, JobStatus, utcnow

logger = logging.getLogger(__name__)
ORPHAN_GRACE_SECONDS = 3600  # never touch files younger than this (uploads/attempts in flight)


def run_cleanup(settings: Settings, session_factory, now: datetime | None = None) -> dict:
    now = now or utcnow()
    stats = {"audio": 0, "jobs": 0, "stuck": 0, "orphans": 0}
    with session_factory() as session:
        cutoff = now - timedelta(days=settings.job_retention_days)
        for job in session.scalars(select(Job).where(Job.created_at < cutoff)):
            storage.delete_file(storage.upload_file(settings, job.id))
            storage.remove_tree(storage.confined(settings, "tmp", job.id))
            session.delete(job)
            stats["jobs"] += 1
        session.commit()

        failed_cutoff = now - timedelta(hours=settings.failed_audio_retention_hours)
        for job in session.scalars(
            select(Job).where(
                Job.status == JobStatus.FAILED, Job.audio_present, Job.failed_at < failed_cutoff
            )
        ):
            storage.delete_file(storage.upload_file(settings, job.id))
            job.audio_present = False
            stats["audio"] += 1
        session.commit()

        stuck_cutoff = now - timedelta(minutes=settings.processing_timeout_minutes + 5)
        for job in session.scalars(
            select(Job).where(Job.status == JobStatus.PROCESSING, Job.started_at < stuck_cutoff)
        ).all():
            jobs.fail_job(
                session, job.id, JobStatus.PROCESSING,
                code=ErrorCode.PROCESSING_TIMEOUT.value,
                message="Processing took too long.", retryable=True,
            )  # fmt: skip
            stats["stuck"] += 1

        known = set(session.scalars(select(Job.id)))
        active = set(session.scalars(select(Job.id).where(Job.status == JobStatus.PROCESSING)))
    stats["orphans"] = _remove_orphans(settings, known, active)
    logger.info("cleanup done: %s", stats)
    return stats


def _old(path, now_ts: float) -> bool:
    return now_ts - path.stat().st_mtime > ORPHAN_GRACE_SECONDS


def _remove_orphans(settings: Settings, known: set[str], active: set[str]) -> int:
    removed, now_ts = 0, time.time()
    uploads = storage.confined(settings, "uploads")
    if uploads.is_dir():
        for f in uploads.iterdir():
            if f.stem not in known and _old(f, now_ts):  # partial upload or purged job
                storage.delete_file(f)
                removed += 1
    tmp = storage.confined(settings, "tmp")
    if tmp.is_dir():
        for d in tmp.iterdir():
            if d.name not in active and _old(d, now_ts):
                storage.remove_tree(d)
                removed += 1
    return removed
