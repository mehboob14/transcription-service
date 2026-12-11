import logging
import re
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from python_multipart.multipart import MultipartParser, parse_options_header
from sqlalchemy.orm import Session

from app import audio, exporters, jobs, ratelimit, storage
from app.api.deps import get_session
from app.errors import AppError, ErrorCode
from app.models import Job, JobStatus
from app.schemas import ErrorEnvelope, JobOut, TranscriptOut, job_out
from app.security import sanitize_filename
from app.worker import enqueue_job

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1/transcriptions",
    tags=["transcriptions"],
    dependencies=[Depends(ratelimit.limit_requests)],
    responses={429: {"model": ErrorEnvelope, "description": "Rate limited (see Retry-After)."}},
)

SessionDep = Annotated[Session, Depends(get_session)]


def load_job(session: Session, job_id: UUID):
    """Unknown and purged ids give the same response."""
    job = jobs.get_job(session, str(job_id))
    if job is None:
        raise AppError(ErrorCode.JOB_NOT_FOUND, 404, "Transcription job not found.")
    return job


@router.get(
    "/{job_id}",
    response_model=JobOut,
    summary="Get a transcription job's status",
    responses={404: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
)
def get_status(job_id: UUID, session: SessionDep) -> JobOut:
    return job_out(load_job(session, job_id))


def _completed(session: Session, job_id: UUID):
    job = load_job(session, job_id)
    if job.status != JobStatus.COMPLETED or job.transcript is None:
        raise AppError(
            ErrorCode.RESULT_NOT_READY,
            409,
            "The transcript is not ready.",
            {"status": JobStatus(job.status).value, "error": job.error},
        )
    return job


@router.get(
    "/{job_id}/result",
    response_model=TranscriptOut,
    summary="Get the transcript of a completed job",
    responses={404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}},
)
def get_result(job_id: UUID, session: SessionDep) -> TranscriptOut:
    return TranscriptOut(**_completed(session, job_id).transcript)


@router.get(
    "/{job_id}/download",
    summary="Download the transcript as txt, json, srt or vtt",
    response_class=Response,
    responses={
        200: {
            "description": "The transcript file (attachment).",
            "content": {t.split(";")[0]: {} for t in exporters.CONTENT_TYPES.values()},
        },
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
)
def download(
    job_id: UUID,
    session: SessionDep,
    format: Annotated[Literal["txt", "json", "srt", "vtt"], Query(description="File format")],
) -> Response:
    job = _completed(session, job_id)
    t = job.transcript
    body = {
        "txt": lambda: exporters.to_txt(t),
        "json": lambda: exporters.to_json(t, job.id, job.audio_metadata),
        "srt": lambda: exporters.to_srt(t),
        "vtt": lambda: exporters.to_vtt(t),
    }[format]()
    name = exporters.download_name(job.original_filename, format)
    return Response(
        body.encode("utf-8"),
        media_type=exporters.CONTENT_TYPES[format],
        headers={"Content-Disposition": exporters.content_disposition(name)},
    )


_LANG = re.compile(r"^[a-z]{2}$")
_TRUE, _FALSE = {"true", "1", "on"}, {"false", "0", "off", ""}
_FORM_OVERHEAD = 1024 * 1024  # multipart framing allowed on top of the file size cap


def _validation(field: str, message: str) -> AppError:
    return AppError(
        ErrorCode.VALIDATION_ERROR,
        422,
        "Invalid request.",
        {"fields": [{"field": field, "message": message}]},
    )


def _too_large(limit_mb: int) -> AppError:
    return AppError(
        ErrorCode.FILE_TOO_LARGE, 413, f"The file is larger than the {limit_mb} MB limit."
    )


async def _receive(request: Request, path, max_bytes: int, limit_mb: int):
    """Stream the multipart body to `path`, enforcing the size cap while receiving.

    Returns (filename, {field: text}); filename is None when no `file` part was sent.
    """
    ctype, params = parse_options_header(request.headers.get("content-type", ""))
    boundary = params.get(b"boundary")
    if ctype != b"multipart/form-data" or not boundary:
        raise _validation("body", "Send the upload as multipart/form-data.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes + _FORM_OVERHEAD:
        raise _too_large(limit_mb)

    st = {"headers": {}, "field": b"", "value": b"", "name": None, "out": None, "size": 0}
    fields: dict[str, bytes] = {}
    filename: list[str | None] = [None]

    def on_part_begin():
        st["headers"], st["name"] = {}, None

    def on_header_field(data, start, end):
        st["field"] += data[start:end]

    def on_header_value(data, start, end):
        st["value"] += data[start:end]

    def on_header_end():
        st["headers"][st["field"].lower()] = st["value"]
        st["field"], st["value"] = b"", b""

    def on_headers_finished():
        disposition = st["headers"].get(b"content-disposition", b"")
        _, dparams = parse_options_header(disposition)
        st["name"] = dparams.get(b"name", b"").decode("utf-8", "replace")
        if st["name"] == "file" and b"filename" in dparams and st["out"] is None:
            filename[0] = dparams[b"filename"].decode("utf-8", "replace")
            st["out"] = storage.open_new_file(path)

    def on_part_data(data, start, end):
        chunk = data[start:end]
        if st["name"] == "file" and st["out"] is not None:
            st["size"] += len(chunk)
            if st["size"] > max_bytes:
                raise _too_large(limit_mb)
            st["out"].write(chunk)  # shortcut: blocking write on the loop, move to a thread if slow
        elif st["name"] in ("word_timestamps", "language"):
            fields[st["name"]] = fields.get(st["name"], b"") + chunk
            if len(fields[st["name"]]) > 64:
                raise _validation(st["name"], "Value is too long.")

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
        },
    )
    try:
        async for chunk in request.stream():
            parser.write(chunk)
        parser.finalize()
    except AppError:
        raise
    except Exception:
        raise _validation("body", "Malformed multipart body.") from None
    finally:
        if st["out"] is not None:
            st["out"].close()
    return filename[0], {k: v.decode("utf-8", "replace") for k, v in fields.items()}


def _parse_options(fields: dict[str, str]) -> tuple[bool, str | None]:
    raw = fields.get("word_timestamps", "").strip().lower()
    if raw not in _TRUE | _FALSE:
        raise _validation("word_timestamps", "Must be true or false.")
    language = fields.get("language", "").strip().lower() or None
    if language is not None and not _LANG.match(language):
        raise _validation("language", "Must be a two-letter ISO-639-1 code such as 'en'.")
    return raw in _TRUE, language


@router.post(
    "",
    status_code=202,
    response_model=JobOut,
    summary="Upload an audio file for transcription",
    dependencies=[Depends(ratelimit.limit_uploads)],
    responses={
        413: {"model": ErrorEnvelope},
        415: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "word_timestamps": {"type": "boolean", "default": False},
                            "language": {"type": "string", "example": "en"},
                        },
                    }
                }
            },
        }
    },
)
async def upload(request: Request, session: SessionDep) -> JobOut:
    settings = request.app.state.settings
    ratelimit.check_capacity(session, settings)
    path = storage.upload_path(settings, storage.new_upload_id())
    keep = False
    try:
        name, fields = await _receive(
            request, path, settings.max_upload_bytes, settings.max_upload_mb
        )
        if name is None:
            raise _validation("file", "A file is required.")
        word_timestamps, language = _parse_options(fields)
        metadata = await run_in_threadpool(audio.probe, path, settings)
        if metadata["duration_seconds"] > settings.max_duration_seconds:
            raise AppError(
                ErrorCode.DURATION_TOO_LONG,
                422,
                f"The audio is longer than the {settings.max_duration_minutes} minute limit.",
            )
        job = jobs.create_job(
            session,
            filename=sanitize_filename(name),
            audio_metadata=metadata,
            word_timestamps=word_timestamps,
            language=language,
        )
        final = storage.confined(settings, "uploads", f"{job.id}.bin")
        path.rename(final)
        try:
            enqueue_job(job.id)
        except Exception:
            logger.exception("enqueue failed")
            session.delete(job)
            session.commit()
            storage.delete_file(final)
            raise AppError(
                ErrorCode.QUEUE_FULL,
                503,
                "The service is busy. Please try again shortly.",
                headers={"Retry-After": "60"},
            ) from None
        keep = True
        return job_out(job)
    except AppError as exc:
        logger.warning("upload rejected: %s", exc.code.value)
        raise
    finally:
        if not keep:
            storage.delete_file(path)


@router.post(
    "/{job_id}/retry",
    status_code=202,
    response_model=JobOut,
    summary="Retry a failed job",
    responses={
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
)
def retry(job_id: UUID, session: SessionDep, request: Request) -> JobOut:
    settings = request.app.state.settings
    job = load_job(session, job_id)
    if job.status != JobStatus.FAILED:
        raise AppError(
            ErrorCode.INVALID_JOB_STATE, 409, "Only failed jobs can be retried.",
            {"status": JobStatus(job.status).value},
        )  # fmt: skip
    if not (job.error or {}).get("retryable"):
        raise AppError(ErrorCode.RETRY_NOT_POSSIBLE, 409, "This failure cannot be retried.")
    if not job.audio_present or not storage.upload_file(settings, job.id).exists():
        raise AppError(
            ErrorCode.RETRY_NOT_POSSIBLE, 409, "The audio is no longer available. Upload it again."
        )
    ratelimit.check_capacity(session, settings)
    previous_error = job.error
    if not jobs.transition(
        session, job.id, JobStatus.FAILED, JobStatus.QUEUED, attempt=Job.attempt + 1
    ):
        raise AppError(ErrorCode.INVALID_JOB_STATE, 409, "The job changed state. Reload it.")
    try:
        enqueue_job(job.id)
    except Exception:
        logger.exception("enqueue failed on retry")
        jobs.transition(session, job.id, JobStatus.QUEUED, JobStatus.FAILED, error=previous_error)
        raise AppError(
            ErrorCode.QUEUE_FULL, 503, "The service is busy. Please try again shortly.",
            headers={"Retry-After": "60"},
        ) from None  # fmt: skip
    session.refresh(job)
    return job_out(job)
