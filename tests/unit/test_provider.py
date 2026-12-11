import json
import logging

import groq
import httpx
import pytest

from app import provider
from app.config import Settings
from app.provider import (
    ChunkResult,
    FakeTranscriber,
    GroqTranscriber,
    ProviderRejected,
    ProviderUnavailable,
    RateLimited,
    Segment,
    Transcriber,
    transcribe_with_retry,
)

KEY = "gsk_SECRETSECRETSECRET123456"


def settings():
    return Settings(_env_file=None, groq_api_key=KEY)


def make(handler):
    client = groq.Groq(
        api_key=KEY,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return GroqTranscriber(settings(), client=client)


@pytest.fixture
def clip(tmp_path):
    p = tmp_path / "c.flac"
    p.write_bytes(b"fLaC")
    return p


OK = {
    "text": " Hello world ",
    "language": "en",
    "segments": [{"id": 0, "start": 0.0, "end": 1.5, "text": " Hello world", "no_speech_prob": 0.01}],
    "words": [{"word": "Hello", "start": 0.0, "end": 0.6}, {"word": "world", "start": 0.7, "end": 1.5}],
}


def test_fake_satisfies_protocol():
    t: Transcriber = FakeTranscriber([ChunkResult("hi", "en", [Segment(0, 1, "hi")])])
    assert t.transcribe(None, None, False).text == "hi"  # type: ignore[arg-type]


def test_groq_success_and_request_shape(clip):
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.content
        return httpx.Response(200, json=OK)

    r = make(handler).transcribe(clip, "en", True)
    assert r.text == "Hello world" and r.language == "en"
    assert r.segments[0].text == "Hello world" and r.words[1].word == "world"
    assert b"verbose_json" in seen["body"] and b"whisper-large-v3" in seen["body"]
    assert seen["body"].count(b'name="timestamp_granularities[]"') == 2


def test_no_words_unless_requested(clip):
    r = make(lambda req: httpx.Response(200, json=OK)).transcribe(clip, None, False)
    assert r.words is None


def test_429_maps_with_retry_after(clip):
    with pytest.raises(RateLimited) as e:
        make(lambda req: httpx.Response(429, headers={"retry-after": "7"}, json={})).transcribe(
            clip, None, False
        )
    assert e.value.retry_after == 7


@pytest.mark.parametrize("status,exc", [(500, ProviderUnavailable), (503, ProviderUnavailable),
                                         (400, ProviderRejected), (413, ProviderRejected)])  # fmt: skip
def test_status_mapping(clip, status, exc):
    with pytest.raises(exc):
        make(lambda req: httpx.Response(status, json={"error": {"message": "x"}})).transcribe(
            clip, None, False
        )


def test_timeout_and_connection_errors(clip):
    def boom(req):
        raise httpx.ConnectTimeout("t", request=req)

    with pytest.raises(ProviderUnavailable):
        make(boom).transcribe(clip, None, False)


def test_error_body_with_key_never_leaks(clip, caplog):
    body = {"error": {"message": f"Invalid API key {KEY} for request"}}
    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderRejected) as e:
        make(lambda req: httpx.Response(401, json=json.loads(json.dumps(body)))).transcribe(
            clip, None, False
        )
    assert KEY not in str(e.value) and KEY not in e.value.message
    assert KEY not in caplog.text and e.value.__cause__ is None


def test_missing_key_refused():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        GroqTranscriber(Settings(_env_file=None))


def run_retry(script, attempts=4):
    sleeps = []
    t = FakeTranscriber(script)
    out = transcribe_with_retry(
        t, None, None, False, max_attempts=attempts, sleep=sleeps.append, jitter=lambda: 0.5
    )  # type: ignore[arg-type]
    return out, t, sleeps


def test_rate_limit_then_success():
    out, t, sleeps = run_retry([RateLimited(10), ProviderUnavailable(), ChunkResult("ok", "en")])
    assert out.text == "ok" and len(t.calls) == 3
    assert sleeps == [10, 4.5]  # retry-after floor, then 2^2 + jitter


def test_invalid_request_not_retried():
    with pytest.raises(ProviderRejected):
        run_retry([ProviderRejected(), ChunkResult("ok", "en")])


def test_gives_up_after_max_attempts_and_caps_backoff():
    sleeps = []
    t = FakeTranscriber([RateLimited(500)] * 3)
    with pytest.raises(RateLimited):
        transcribe_with_retry(t, None, None, False, max_attempts=3, sleep=sleeps.append)  # type: ignore[arg-type]
    assert len(t.calls) == 3 and sleeps == [provider.MAX_BACKOFF_SECONDS] * 2


def test_segments_the_model_rates_as_non_speech_are_dropped(clip):
    body = {
        "text": " you Hello",
        "language": "en",
        "segments": [
            {"start": 0, "end": 0.6, "text": " you", "no_speech_prob": 0.7},
            {"start": 1, "end": 2, "text": " Hello", "no_speech_prob": 0.02},
        ],
        "words": [{"word": "you", "start": 0, "end": 0.5}, {"word": "Hello", "start": 1, "end": 2}],
    }
    r = make(lambda req: httpx.Response(200, json=body)).transcribe(clip, None, True)
    assert [s.text for s in r.segments] == ["Hello"] and r.text == "Hello"
    assert [w.word for w in r.words] == ["Hello"]
