import random

import pytest

from app import audio
from app.merge import build_transcript, merge_chunks
from app.provider import ChunkResult, Segment, Word


def seg(a, b, t):
    return Segment(a, b, t)


def test_plan_chunks():
    assert audio.plan_chunks(180, 600, 2) == [(0, 180)]
    assert audio.plan_chunks(600, 600, 2) == [(0, 600)]
    w = audio.plan_chunks(2700, 600, 2)
    assert len(w) == 5 and w[1][0] == 598 and w[-1][0] + w[-1][1] == 2700
    assert all(b - a == 2 for (s, ln), (a, _) in zip(w, w[1:], strict=False) for b in [s + ln])
    assert len(audio.plan_chunks(7200, 600, 2)) == 13


def test_offsets_applied():
    windows = [(0, 600), (598, 600)]
    r = [ChunkResult("a", "en", [seg(1, 2, "a")]), ChunkResult("b", "en", [seg(10, 14, "b")])]
    segs, _ = merge_chunks(r, windows, 1198)
    assert [(s["start"], s["end"]) for s in segs] == [(1, 2), (608, 612)]


def test_boundary_sentence_appears_once():
    windows = [(0, 600), (598, 600)]  # overlap 598..600, midpoint 599
    first = ChunkResult("", "en", [seg(598.2, 600, "so that is it")])
    second = ChunkResult("", "en", [seg(0.2, 2, "so that is it")])  # abs 598.2: earlier chunk owns it
    segs, _ = merge_chunks([first, second], windows, 1198)
    assert [s["text"] for s in segs] == ["so that is it"]
    second2 = ChunkResult("", "en", [seg(1.5, 3, "later sentence")])  # abs 599.5 >= midpoint
    segs, _ = merge_chunks([ChunkResult("", "en", []), second2], windows, 1198)
    assert [s["text"] for s in segs] == ["later sentence"]


def test_words_none_unless_all_chunks_have_words_and_ordered():
    windows = [(0, 10)]
    r = ChunkResult("x", "en", [seg(0, 1, "x")], [Word(0.5, 0.9, "x")])
    assert merge_chunks([r], windows, 10)[1] == [{"start": 0.5, "end": 0.9, "word": "x"}]
    assert merge_chunks([ChunkResult("x", "en", [seg(0, 1, "x")])], windows, 10)[1] is None


def test_clamps_and_renumbers():
    r = ChunkResult("", "en", [seg(0, 5, "a"), seg(3, 20, "b")])
    segs, _ = merge_chunks([r], [(0, 10)], 10)
    assert segs == [
        {"id": 0, "start": 0, "end": 3, "text": "a"},
        {"id": 1, "start": 3, "end": 10, "text": "b"},
    ]


def test_no_speech_and_language():
    t = build_transcript([ChunkResult("", "fr", [])], [(0, 20)], 20, model="m", language=None)
    assert t["no_speech"] is True and t["text"] == "" and t["segments"] == []
    assert t["language"] == "fr"
    t = build_transcript([ChunkResult("", "fr", [])], [(0, 20)], 20, model="m", language="es")
    assert t["language"] == "es"


@pytest.mark.parametrize("seed", range(25))
def test_invariants_hold_for_random_chunks(seed):
    rng = random.Random(seed)
    duration = rng.uniform(700, 2500)
    windows = audio.plan_chunks(duration, 600, 2)
    results = []
    for _, length in windows:
        t, items = 0.0, []
        while t < length:
            a = t + rng.uniform(0, 3)
            b = a + rng.uniform(0.1, 6)  # may run past the chunk end
            items.append(seg(a, b, "w"))
            t = a + rng.uniform(0, 4)
        results.append(ChunkResult("", "en", [s for s in items if s.start < length],
                                   [Word(s.start, s.end, "w") for s in items if s.start < length]))  # fmt: skip
    tr = build_transcript(results, windows, duration, model="m", language=None)
    for key in ("segments", "words"):
        prev_end = 0.0
        for item in tr[key]:
            assert 0 <= item["start"] <= item["end"] <= tr["duration"]
            assert item["start"] >= prev_end - 1e-9
            prev_end = item["end"]
    assert [s["id"] for s in tr["segments"]] == list(range(len(tr["segments"])))
    assert tr["text"] == " ".join(s["text"] for s in tr["segments"]).strip()
