"""The only module that runs external processes (ffprobe now, ffmpeg in task group 5).

Rules: argument lists only (never a shell), server-generated paths only, stdin disabled,
protocols limited to `file`, and a timeout on every call. ffprobe/ffmpeg stderr is logged
at most as a short sanitized note and never returned to clients.
"""

import json
import logging
import subprocess
from pathlib import Path

from app.config import Settings
from app.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

SUPPORTED = "MP3, WAV, M4A/AAC, FLAC, OGG, WEBM, MP4 (audio)"

# ffprobe format_name -> our short format name
_CONTAINERS = {
    "mp3": "mp3",
    "wav": "wav",
    "flac": "flac",
    "ogg": "ogg",
    "matroska,webm": "webm",
    "mov,mp4,m4a,3gp,3g2,mj2": "m4a",  # becomes "mp4" when a video stream is present
}
_CODECS = {"mp3", "aac", "flac", "vorbis", "opus", "alac"}
_SIGNATURES = (b"ID3", b"RIFF", b"fLaC", b"OggS", b"\x1aE\xdf\xa3")


def _looks_like_audio(head: bytes) -> bool:
    """Magic bytes of a supported container: tells 'damaged audio' from 'not audio'."""
    return (
        head.startswith(_SIGNATURES)
        or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
        or head[4:8] == b"ftyp"
    )


def _unsupported() -> AppError:
    return AppError(
        ErrorCode.UNSUPPORTED_FORMAT, 415, f"Unsupported file type. Supported formats: {SUPPORTED}."
    )


def _corrupt() -> AppError:
    return AppError(ErrorCode.CORRUPT_AUDIO, 422, "The audio file is damaged and cannot be read.")


def probe(path: Path, settings: Settings) -> dict:
    """Inspect an uploaded file's content; return audio metadata or raise AppError."""
    size = path.stat().st_size
    if size == 0:
        raise AppError(ErrorCode.EMPTY_FILE, 422, "The uploaded file is empty.")
    with path.open("rb") as f:
        head = f.read(16)

    cmd = [
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-print_format", "json", "-show_format", "-show_streams", str(path),
    ]  # fmt: skip
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=settings.ffprobe_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.warning("ffprobe timed out")
        raise _corrupt() from None

    if proc.returncode != 0:
        raise _corrupt() if _looks_like_audio(head) else _unsupported()
    try:
        info = json.loads(proc.stdout)
    except ValueError:
        raise _corrupt() from None

    fmt = info.get("format", {})
    container = _CONTAINERS.get(fmt.get("format_name", ""))
    if container is None:
        raise _unsupported()
    streams = info.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if audio is None:
        if streams:
            raise AppError(ErrorCode.NO_AUDIO_STREAM, 422, "The file contains no audio track.")
        raise _corrupt()
    codec = audio.get("codec_name", "")
    if codec not in _CODECS and not codec.startswith("pcm_"):
        raise _unsupported()
    try:
        duration = float(fmt.get("duration") or audio.get("duration") or 0)
    except ValueError:
        duration = 0.0
    if duration <= 0:
        raise _corrupt()

    if container == "m4a" and any(s.get("codec_type") == "video" for s in streams):
        container = "mp4"

    def _int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    return {
        "size_bytes": size,
        "format": container,
        "codec": codec,
        "duration_seconds": round(duration, 3),
        "sample_rate": _int(audio.get("sample_rate")),
        "channels": _int(audio.get("channels")),
        "bit_rate": _int(audio.get("bit_rate") or fmt.get("bit_rate")),
    }


def _run_ffmpeg(args: list[str], timeout: int) -> None:
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file", *args]
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        logger.warning("ffmpeg timed out")
        raise AppError(ErrorCode.PROCESSING_TIMEOUT, 500, "Audio processing timed out.") from None
    if proc.returncode != 0:
        logger.warning("ffmpeg failed with exit code %s", proc.returncode)
        raise AppError(
            ErrorCode.AUDIO_PROCESSING_FAILED, 500, "The audio could not be processed."
        )


def normalize(src: Path, dst: Path, settings: Settings) -> float:
    """Mono 16 kHz FLAC, reading at most MAX_DURATION+1 s; returns the real duration.

    Raises DURATION_TOO_LONG when the decoded audio exceeds the limit (header lied).
    """
    limit = settings.max_duration_seconds
    _run_ffmpeg(
        ["-t", str(limit + 1), "-i", str(src), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "flac", str(dst)],
        timeout=settings.processing_timeout_minutes * 60,
    )  # fmt: skip
    duration = probe(dst, settings)["duration_seconds"]
    if duration > limit:
        raise AppError(
            ErrorCode.DURATION_TOO_LONG,
            422,
            f"The audio is longer than the {settings.max_duration_minutes} minute limit.",
        )
    return duration


def plan_chunks(duration: float, chunk: int, overlap: int) -> list[tuple[float, float]]:
    """(start, length) windows; consecutive windows overlap by `overlap` seconds."""
    chunks, start = [], 0.0
    while True:
        chunks.append((start, min(chunk, duration - start)))
        if start + chunk >= duration:
            return chunks
        start += chunk - overlap


def cut(src: Path, dst: Path, start: float, length: float, settings: Settings) -> None:
    _run_ffmpeg(
        ["-ss", str(start), "-t", str(length), "-i", str(src), "-c:a", "flac", str(dst)],
        timeout=settings.processing_timeout_minutes * 60,
    )
