"""Transcript exports (pure functions): txt, json, srt, vtt."""

import json
import re
from urllib.parse import quote


def timestamp(seconds: float, sep: str) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _cue_text(text: str) -> str:
    # a blank line or "-->" inside a cue would corrupt the subtitle file
    text = text.replace("-->", "->")
    return "\n".join(line for line in text.splitlines() if line.strip()) or " "


def to_txt(transcript: dict) -> str:
    paragraphs = [s["text"] for s in transcript["segments"]]
    return "\n\n".join(paragraphs) + ("\n" if paragraphs else "")


def to_json(transcript: dict, job_id: str, metadata: dict) -> str:
    body = {"job_id": job_id, "metadata": metadata, **transcript}
    return json.dumps(body, ensure_ascii=False, indent=2) + "\n"


def to_srt(transcript: dict) -> str:
    cues = [
        f"{i}\n{timestamp(s['start'], ',')} --> {timestamp(s['end'], ',')}\n"
        f"{_cue_text(s['text'])}\n"
        for i, s in enumerate(transcript["segments"], 1)
    ]
    return "\n".join(cues)


def to_vtt(transcript: dict) -> str:
    cues = []
    for s in transcript["segments"]:
        text = _cue_text(s["text"]).replace("&", "&amp;").replace("<", "&lt;")
        cues.append(f"{timestamp(s['start'], '.')} --> {timestamp(s['end'], '.')}\n{text}\n")
    return "WEBVTT\n\n" + "\n".join(cues)


CONTENT_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "srt": "application/x-subrip; charset=utf-8",
    "vtt": "text/vtt; charset=utf-8",
}


def download_name(original: str, fmt: str) -> str:
    stem = original.rsplit(".", 1)[0] if "." in original else original
    return f"{stem or 'transcript'}.{fmt}"


def content_disposition(filename: str) -> str:
    """RFC 6266 attachment with an ASCII fallback and RFC 5987 UTF-8 name; header-injection safe."""
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"
