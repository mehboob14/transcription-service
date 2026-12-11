"""One processing attempt for a job: normalize, chunk, transcribe, merge, store, clean up."""

import logging

from celery.exceptions import SoftTimeLimitExceeded

from app import audio, jobs, merge, storage
from app.config import Settings
from app.errors import AppError, ErrorCode
from app.log import job_id_var
from app.models import JobStatus
from app.provider import ProviderError, Transcriber, transcribe_with_retry

logger = logging.getLogger(__name__)
PROVIDER_LIMIT_BYTES = 25 * 1024 * 1024


def _fail(session, job_id, code: str, message: str, retryable: bool) -> None:
    jobs.fail_job(
        session, job_id, JobStatus.PROCESSING, code=code, message=message, retryable=retryable
    )


def run(job_id: str, settings: Settings, session_factory, transcriber: Transcriber) -> None:
    token = job_id_var.set(job_id)
    work = storage.temp_dir(settings, job_id)
    try:
        with session_factory() as session:
            job = jobs.get_job(session, job_id)
            if job is None or job.status not in (JobStatus.QUEUED, JobStatus.PROCESSING):
                return  # duplicate or stale delivery
            if job.status == JobStatus.QUEUED and not jobs.transition(
                session, job_id, JobStatus.QUEUED, JobStatus.PROCESSING
            ):
                return
            word_timestamps, language = job.word_timestamps, job.language
            try:
                _process(session, job_id, settings, transcriber, work, word_timestamps, language)
            except SoftTimeLimitExceeded:
                _fail(session, job_id, ErrorCode.PROCESSING_TIMEOUT.value,
                      "Processing took too long.", True)  # fmt: skip
            except ProviderError as exc:
                logger.warning("job failed: %s", exc.code)
                _fail(session, job_id, exc.code, exc.message, exc.retryable)
            except AppError as exc:
                logger.warning("job failed: %s", exc.code.value)
                retryable = exc.code == ErrorCode.PROCESSING_TIMEOUT
                _fail(session, job_id, exc.code.value, exc.message, retryable)
            except Exception:
                logger.exception("job failed unexpectedly")
                _fail(session, job_id, ErrorCode.INTERNAL_ERROR.value,
                      "Something went wrong while processing the audio.", True)  # fmt: skip
    finally:
        storage.remove_tree(work)
        job_id_var.reset(token)


def _process(session, job_id, settings, transcriber, work, word_timestamps, language) -> None:
    src = storage.upload_file(settings, job_id)
    if not src.exists():
        raise AppError(ErrorCode.AUDIO_PROCESSING_FAILED, 500, "The uploaded audio is missing.")
    normalized = work / "normalized.flac"
    duration = audio.normalize(src, normalized, settings)

    windows = audio.plan_chunks(duration, settings.chunk_seconds, settings.chunk_overlap_seconds)
    jobs.update_progress(
        session, job_id, stage="transcribing", chunks_total=len(windows), chunks_completed=0,
        percent=5,
    )  # fmt: skip
    results = []
    for i, (start, length) in enumerate(windows):
        if len(windows) == 1:
            clip = normalized
        else:
            clip = work / f"chunk{i}.flac"
            audio.cut(normalized, clip, start, length, settings)
        if clip.stat().st_size >= PROVIDER_LIMIT_BYTES:
            raise AppError(ErrorCode.AUDIO_PROCESSING_FAILED, 500, "The audio chunk is too large.")
        results.append(
            transcribe_with_retry(
                transcriber, clip, language, word_timestamps,
                max_attempts=settings.provider_max_attempts,
            )  # fmt: skip
        )
        jobs.update_progress(
            session, job_id, stage="transcribing", chunks_completed=i + 1,
            percent=5 + int(90 * (i + 1) / len(windows)),
        )  # fmt: skip

    jobs.update_progress(session, job_id, stage="finalizing", percent=96)
    transcript = merge.build_transcript(
        results, windows, duration, model=settings.groq_model, language=language
    )
    if jobs.complete_job(session, job_id, transcript):
        storage.delete_file(src)  # audio is deleted as soon as the job completes
        job = jobs.get_job(session, job_id)
        job.audio_present = False
        session.commit()
