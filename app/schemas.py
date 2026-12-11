"""Pydantic API models (they also drive the OpenAPI document)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ErrorInfo(BaseModel):
    code: str
    message: str
    retryable: bool | None = None


class ErrorEnvelope(BaseModel):
    """Body of every API error response."""

    class Body(BaseModel):
        code: str = Field(examples=["JOB_NOT_FOUND"])
        message: str = Field(examples=["Job not found."])
        details: Any = None

    error: Body


class AudioMetadata(BaseModel):
    size_bytes: int
    format: str
    codec: str | None = None
    duration_seconds: float
    sample_rate: int | None = None
    channels: int | None = None
    bit_rate: int | None = Field(None, description="Bits per second; null when not reported.")


class JobOptions(BaseModel):
    word_timestamps: bool = False
    language: str | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "3f2b8c1e-5a47-4e0b-9d63-1c2f7a9e4b10",
                "status": "processing",
                "stage": "transcribing",
                "percent": 45,
                "chunks_completed": 2,
                "chunks_total": 5,
                "attempt": 1,
                "original_filename": "interview.mp3",
                "options": {"word_timestamps": False, "language": None},
                "metadata": {
                    "size_bytes": 5242880,
                    "format": "mp3",
                    "codec": "mp3",
                    "duration_seconds": 2700.0,
                    "sample_rate": 44100,
                    "channels": 2,
                    "bit_rate": 128000,
                },
                "error": None,
                "created_at": "2026-12-09T10:00:00Z",
                "started_at": "2026-12-09T10:00:02Z",
                "completed_at": None,
                "failed_at": None,
            }
        },
    )

    id: str
    status: str
    stage: str | None = None
    percent: int
    chunks_completed: int
    chunks_total: int
    attempt: int
    original_filename: str
    options: JobOptions
    metadata: AudioMetadata
    error: ErrorInfo | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    failed_at: datetime | None = None


class SegmentOut(BaseModel):
    id: int
    start: float
    end: float
    text: str


class WordOut(BaseModel):
    word: str
    start: float
    end: float


class TranscriptOut(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "text": "Hello world.",
                "language": "en",
                "model": "whisper-large-v3",
                "duration": 3.2,
                "no_speech": False,
                "segments": [{"id": 0, "start": 0.0, "end": 1.6, "text": "Hello world."}],
                "words": None,
            }
        }
    )
    text: str
    language: str | None
    model: str
    duration: float
    no_speech: bool
    segments: list[SegmentOut]
    words: list[WordOut] | None = Field(
        None, description="Null unless word_timestamps was requested."
    )


def job_out(job) -> JobOut:
    return JobOut(
        id=job.id,
        status=job.status,
        stage=job.stage,
        percent=job.percent,
        chunks_completed=job.chunks_completed,
        chunks_total=job.chunks_total,
        attempt=job.attempt,
        original_filename=job.original_filename,
        options=JobOptions(word_timestamps=job.word_timestamps, language=job.language),
        metadata=AudioMetadata(**job.audio_metadata),
        error=ErrorInfo(**job.error) if job.error else None,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        failed_at=job.failed_at,
    )
