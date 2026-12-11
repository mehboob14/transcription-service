"""Celery application (pipeline task is added in task group 5)."""

from functools import lru_cache

from celery import Celery
from celery.signals import worker_init

from app import cleanup, pipeline
from app.config import get_settings, require_worker_settings
from app.db import make_engine, make_session_factory
from app.provider import GroqTranscriber

settings = get_settings()
celery_app = Celery("transcription", broker=settings.redis_url)
celery_app.conf.worker_concurrency = settings.worker_concurrency
celery_app.conf.worker_prefetch_multiplier = 1


@worker_init.connect
def _require_key_at_startup(**_) -> None:
    require_worker_settings(settings)  # refuse to start without GROQ_API_KEY


@lru_cache
def _session_factory():
    return make_session_factory(make_engine(settings))


@celery_app.task(
    name="app.worker.process_job",
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=settings.processing_timeout_minutes * 60,
)
def process_job(job_id: str) -> None:
    require_worker_settings(settings)  # the web process never needs the key; the worker does
    pipeline.run(job_id, settings, _session_factory(), GroqTranscriber(settings))


def enqueue_job(job_id: str) -> None:
    celery_app.send_task("app.worker.process_job", args=[job_id])


celery_app.conf.beat_schedule = {
    "hourly-cleanup": {"task": "app.worker.cleanup_task", "schedule": 3600.0},
}


@celery_app.task(name="app.worker.cleanup_task")
def cleanup_task() -> dict:
    return cleanup.run_cleanup(settings, _session_factory())
