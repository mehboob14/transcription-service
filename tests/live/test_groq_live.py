"""Live contract test against the real Groq API.

Run: GROQ_API_KEY=... LIVE_SAMPLE_AUDIO=path/to/5s-speech.flac pytest -m live
The sample must be a short English clip of the JFK "ask not" line (samples/jfk.flac).
"""

import os
from pathlib import Path

import pytest

from app.config import Settings
from app.provider import GroqTranscriber

SAMPLE = os.environ.get("LIVE_SAMPLE_AUDIO")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("GROQ_API_KEY"), reason="GROQ_API_KEY not set"),
    pytest.mark.skipif(not SAMPLE, reason="LIVE_SAMPLE_AUDIO not set"),
]


def test_short_clip_with_word_timestamps():
    result = GroqTranscriber(Settings()).transcribe(Path(SAMPLE), "en", True)
    assert "country" in result.text.lower()
    assert result.segments and result.words
    assert all(w.end >= w.start for w in result.words)
