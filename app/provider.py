"""Transcription provider seam: protocol, Groq implementation, fake for tests, retry policy.

Provider error text is never copied into job errors or logs; only the fixed messages below.
"""

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import groq

from app.config import Settings

logger = logging.getLogger(__name__)

MAX_BACKOFF_SECONDS = 60


@dataclass
class Segment:
    start: float
    end: float
    text: str
    no_speech_prob: float | None = None


@dataclass
class Word:
    start: float
    end: float
    word: str


@dataclass
class ChunkResult:
    """One chunk's transcript with times relative to the chunk start."""

    text: str
    language: str | None
    segments: list[Segment] = field(default_factory=list)
    words: list[Word] | None = None


class ProviderError(Exception):
    """Base class; `code` and `message` are the only things that reach the job record."""

    code = "PROVIDER_UNAVAILABLE"
    message = "The transcription service is temporarily unavailable."
    retryable = True


class RateLimited(ProviderError):
    code = "PROVIDER_RATE_LIMITED"
    message = "The transcription provider is busy. Please retry in a few minutes."

    def __init__(self, retry_after: float | None = None):
        super().__init__()
        self.retry_after = retry_after


class ProviderUnavailable(ProviderError):
    pass


class ProviderRejected(ProviderError):
    code = "PROVIDER_REJECTED"
    message = "The transcription provider could not process this audio."
    retryable = False


class Transcriber(Protocol):
    def transcribe(
        self, path: Path, language: str | None, word_timestamps: bool
    ) -> ChunkResult: ...


class FakeTranscriber:
    """Returns scripted results or raises scripted errors, one per call."""

    def __init__(self, script: list[ChunkResult | Exception] | None = None):
        self.script = list(script or [])
        self.calls: list[tuple[Path, str | None, bool]] = []

    def transcribe(self, path: Path, language: str | None, word_timestamps: bool) -> ChunkResult:
        self.calls.append((path, language, word_timestamps))
        item = self.script.pop(0) if self.script else ChunkResult("hello", language or "en")
        if isinstance(item, Exception):
            raise item
        return item


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


class GroqTranscriber:
    def __init__(self, settings: Settings, client: groq.Groq | None = None):
        key = settings.groq_api_key
        if client is None:
            if key is None:
                raise RuntimeError("Missing required setting: GROQ_API_KEY")
            client = groq.Groq(api_key=key.get_secret_value(), timeout=120, max_retries=0)
        self._client = client
        self._model = settings.groq_model

    def transcribe(self, path: Path, language: str | None, word_timestamps: bool) -> ChunkResult:
        granularities = ["segment", "word"] if word_timestamps else ["segment"]
        kwargs = {"language": language} if language else {}
        try:
            with path.open("rb") as f:
                resp = self._client.audio.transcriptions.create(
                    file=(path.name, f.read()),
                    model=self._model,
                    response_format="verbose_json",
                    timestamp_granularities=granularities,
                    **kwargs,
                )
        except groq.RateLimitError as exc:
            raise RateLimited(_retry_after(exc)) from None
        except (groq.APITimeoutError, groq.APIConnectionError):
            raise ProviderUnavailable() from None
        except groq.APIStatusError as exc:
            logger.warning("provider error status=%s", exc.status_code)
            if exc.status_code >= 500:
                raise ProviderUnavailable() from None
            raise ProviderRejected() from None
        return _map_response(resp, word_timestamps)


def _retry_after(exc: groq.RateLimitError) -> float | None:
    try:
        return float(exc.response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


# shortcut: Whisper invents text ("you", "Thanks for watching") on silence; segments it itself rates
# as probably-not-speech are dropped. Raise the threshold if real quiet speech gets lost.
NO_SPEECH_THRESHOLD = 0.6


def _map_response(resp, word_timestamps: bool) -> ChunkResult:
    segments, dropped = [], []
    for s in _get(resp, "segments") or []:
        start, end = float(_get(s, "start", 0)), float(_get(s, "end", 0))
        prob = _get(s, "no_speech_prob")
        if prob is not None and prob > NO_SPEECH_THRESHOLD:
            dropped.append((start, end))
            continue
        segments.append(Segment(start, end, str(_get(s, "text", "")).strip(), prob))
    words = None
    if word_timestamps:
        words = [
            Word(float(_get(w, "start", 0)), float(_get(w, "end", 0)), str(_get(w, "word", "")))
            for w in (_get(resp, "words") or [])
            if not any(a <= float(_get(w, "start", 0)) < b for a, b in dropped)
        ]
    return ChunkResult(
        text=" ".join(s.text for s in segments),
        language=_get(resp, "language"),
        segments=segments,
        words=words,
    )


def transcribe_with_retry(
    transcriber: Transcriber,
    path: Path,
    language: str | None,
    word_timestamps: bool,
    *,
    max_attempts: int,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = lambda: random.uniform(0, 1),  # noqa: S311
) -> ChunkResult:
    """Retry RateLimited/ProviderUnavailable with backoff; never retry ProviderRejected."""
    for attempt in range(1, max_attempts + 1):
        try:
            return transcriber.transcribe(path, language, word_timestamps)
        except ProviderError as exc:
            if not exc.retryable or attempt == max_attempts:
                raise
            floor = getattr(exc, "retry_after", None) or 0
            delay = min(MAX_BACKOFF_SECONDS, max(floor, 2**attempt + jitter()))
            logger.warning(
                "provider retry %s/%s in %.1fs: %s", attempt, max_attempts, delay, exc.code
            )
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover
