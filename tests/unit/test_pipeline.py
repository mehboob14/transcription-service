import logging
import shutil

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from app import jobs, pipeline, provider, storage
from app.models import JobStatus
from app.provider import ChunkResult, FakeTranscriber, ProviderRejected, RateLimited, Segment, Word
from tests.helpers import make_job

FILENAME = "my-private-meeting-notes.wav"
SPOKEN = "confidential merger discussion"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(provider.time, "sleep", lambda s: None)


@pytest.fixture
def setup(app, settings, audio_files):
    def _make(src="tone.wav"):
        job = make_job(app, filename=FILENAME, word_timestamps=True)
        storage.upload_path(settings, "0" * 32)  # creates the uploads dir
        shutil.copy(audio_files[src], storage.upload_file(settings, job.id))
        return job

    return _make


def run(app, settings, job, transcriber):
    pipeline.run(job.id, settings, app.state.session_factory, transcriber)
    with app.state.session_factory() as s:
        return jobs.get_job(s, job.id)


def result(text=SPOKEN):
    return ChunkResult(text, "en", [Segment(0.0, 1.0, text)], [Word(0.0, 0.5, "confidential")])


def test_success_single_chunk(app, settings, setup, caplog):
    job = setup()
    caplog.set_level(logging.DEBUG)
    t = FakeTranscriber([result()])
    done = run(app, settings, job, t)
    assert done.status == JobStatus.COMPLETED and done.percent == 100
    assert done.transcript["text"] == SPOKEN and done.transcript["words"]
    assert done.chunks_total == 1 and done.chunks_completed == 1
    assert done.audio_present is False
    assert not storage.upload_file(settings, job.id).exists()
    assert not (settings.data_dir / "tmp" / job.id).exists()
    assert t.calls[0][1:] == (None, True)
    assert FILENAME not in caplog.text and SPOKEN not in caplog.text


def test_multi_chunk_offsets_and_progress(app, settings, setup):
    settings.chunk_seconds, settings.chunk_overlap_seconds = 1, 0  # 2 s tone -> 2 chunks
    job = setup()
    t = FakeTranscriber([ChunkResult("a", "en", [Segment(0, 0.5, "a")]),
                         ChunkResult("b", "en", [Segment(0.1, 0.6, "b")])])  # fmt: skip
    done = run(app, settings, job, t)
    assert done.status == JobStatus.COMPLETED and done.chunks_total == 2
    segs = done.transcript["segments"]
    assert [s["text"] for s in segs] == ["a", "b"]
    assert segs[1]["start"] == pytest.approx(1.1, abs=0.01)
    assert done.transcript["words"] is None


def test_provider_outage_fails_retryable_and_keeps_audio(app, settings, setup, caplog):
    job = setup()
    caplog.set_level(logging.DEBUG)
    done = run(app, settings, job, FakeTranscriber([RateLimited(1)] * 4))
    assert done.status == JobStatus.FAILED
    assert done.error == {
        "code": "PROVIDER_RATE_LIMITED", "message": provider.RateLimited.message, "retryable": True,
    }  # fmt: skip
    assert storage.upload_file(settings, job.id).exists()  # kept so the user can retry
    assert FILENAME not in caplog.text


def test_rejected_is_not_retryable(app, settings, setup):
    done = run(app, settings, setup(), FakeTranscriber([ProviderRejected()]))
    assert done.error["code"] == "PROVIDER_REJECTED" and done.error["retryable"] is False


def test_decode_failure(app, settings, setup, tmp_path):
    job = setup()
    storage.upload_file(settings, job.id).write_bytes(b"not audio at all" * 100)
    done = run(app, settings, job, FakeTranscriber())
    assert done.status == JobStatus.FAILED and done.error["code"] == "AUDIO_PROCESSING_FAILED"
    assert not (settings.data_dir / "tmp" / job.id).exists()


def test_timeout(app, settings, setup):
    done = run(app, settings, setup(), FakeTranscriber([SoftTimeLimitExceeded()]))
    assert done.error["code"] == "PROCESSING_TIMEOUT" and done.error["retryable"] is True


def test_real_duration_over_limit(app, settings, setup):
    # decoded length is re-measured after normalizing, so a lying upload-time probe cannot bypass it
    settings.max_duration_minutes = 0
    done = run(app, settings, setup("tone.wav"), FakeTranscriber())
    assert done.error["code"] == "DURATION_TOO_LONG" and done.error["retryable"] is False


def test_unexpected_error_is_generic(app, settings, setup, caplog):
    done = run(app, settings, setup(), FakeTranscriber([RuntimeError("secret internals /etc/x")]))
    assert done.error["code"] == "INTERNAL_ERROR" and "secret" not in done.error["message"]


def test_duplicate_delivery_is_ignored(app, settings, setup):
    job = setup()
    t = FakeTranscriber([result()])
    run(app, settings, job, t)
    run(app, settings, job, t)  # already completed
    assert len(t.calls) == 1


def test_silent_audio_completes_with_no_speech(app, settings, setup):
    done = run(app, settings, setup("silence.wav"), FakeTranscriber([ChunkResult("", "en", [])]))
    assert done.status == JobStatus.COMPLETED
    assert done.transcript["no_speech"] is True and done.transcript["segments"] == []


def test_oversized_chunk_is_refused_before_upload(app, settings, setup, monkeypatch):
    monkeypatch.setattr(pipeline, "PROVIDER_LIMIT_BYTES", 1)
    t = FakeTranscriber()
    done = run(app, settings, setup(), t)
    assert done.error["code"] == "AUDIO_PROCESSING_FAILED" and t.calls == []
