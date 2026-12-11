"""Error codes and the single error envelope used by every API error response."""

from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    NO_AUDIO_STREAM = "NO_AUDIO_STREAM"
    EMPTY_FILE = "EMPTY_FILE"
    CORRUPT_AUDIO = "CORRUPT_AUDIO"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    DURATION_TOO_LONG = "DURATION_TOO_LONG"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    RESULT_NOT_READY = "RESULT_NOT_READY"
    INVALID_JOB_STATE = "INVALID_JOB_STATE"
    RETRY_NOT_POSSIBLE = "RETRY_NOT_POSSIBLE"
    RATE_LIMITED = "RATE_LIMITED"
    QUEUE_FULL = "QUEUE_FULL"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # job failure codes (stored on failed jobs)
    PROVIDER_RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_REJECTED = "PROVIDER_REJECTED"
    AUDIO_PROCESSING_FAILED = "AUDIO_PROCESSING_FAILED"
    PROCESSING_TIMEOUT = "PROCESSING_TIMEOUT"


class AppError(Exception):
    """Raise anywhere to produce a safe, documented error response."""

    def __init__(
        self,
        code: ErrorCode,
        status_code: int,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.details = details
        self.headers = headers


def error_response(
    code: ErrorCode,
    status_code: int,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = {"error": {"code": code.value, "message": message, "details": details}}
    return JSONResponse(body, status_code=status_code, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.code, exc.status_code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Field names and messages only: never echo submitted values.
        details = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return error_response(
            ErrorCode.VALIDATION_ERROR, 422, "The request is invalid.", {"fields": details}
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 405:
            code, msg = ErrorCode.METHOD_NOT_ALLOWED, "This method is not allowed here."
        elif exc.status_code == 404:
            code, msg = ErrorCode.NOT_FOUND, "Resource not found."
        else:
            code, msg = ErrorCode.INTERNAL_ERROR, "The request could not be processed."
        headers = dict(exc.headers) if exc.headers else None
        return error_response(code, exc.status_code, msg, None, headers)
