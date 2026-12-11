"""Merge per-chunk provider results into one transcript (pure functions)."""

from app.provider import ChunkResult


def merge_chunks(
    results: list[ChunkResult],
    windows: list[tuple[float, float]],
    duration: float,
) -> tuple[list[dict], list[dict] | None]:
    """Offset by chunk start; split each overlap at its midpoint; clamp; renumber.

    Chunk k keeps items whose absolute start is in [mid(k-1,k), mid(k,k+1)).
    """
    mids = [
        (windows[k + 1][0] + (windows[k][0] + windows[k][1])) / 2 for k in range(len(windows) - 1)
    ]
    segments: list[tuple[float, float, str]] = []
    words: list[tuple[float, float, str]] | None = (
        [] if all(r.words is not None for r in results) else None
    )
    for k, (res, (offset, _)) in enumerate(zip(results, windows, strict=True)):
        lo = mids[k - 1] if k > 0 else float("-inf")
        hi = mids[k] if k < len(mids) else float("inf")
        for s in res.segments:
            if lo <= s.start + offset < hi and s.text.strip():
                segments.append((s.start + offset, s.end + offset, s.text.strip()))
        if words is not None:
            for w in res.words or []:
                if lo <= w.start + offset < hi:
                    words.append((w.start + offset, w.end + offset, w.word.strip()))
    return _finish(segments, duration, "text"), (
        None if words is None else _finish(words, duration, "word")
    )


def _finish(items: list[tuple[float, float, str]], duration: float, key: str) -> list[dict]:
    items = sorted(items, key=lambda i: i[0])
    out = []
    for i, (start, end, value) in enumerate(items):
        start = min(max(start, 0.0), duration)
        end = min(max(end, start), duration)
        if i + 1 < len(items):  # no overlap with the next item
            end = min(end, max(items[i + 1][0], start))
        entry = {"start": round(start, 3), "end": round(end, 3), key: value}
        out.append({"id": i, **entry} if key == "text" else entry)
    return out


def build_transcript(
    results: list[ChunkResult],
    windows: list[tuple[float, float]],
    duration: float,
    *,
    model: str,
    language: str | None,
) -> dict:
    segments, words = merge_chunks(results, windows, duration)
    text = " ".join(s["text"] for s in segments).strip()
    detected = language or next((r.language for r in results if r.language), None)
    return {
        "text": text,
        "language": detected,
        "model": model,
        "duration": round(duration, 3),
        "segments": segments,
        "words": words,
        "no_speech": not text,
    }

