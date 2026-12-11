import pytest
from pydantic import ValidationError

from app.config import Settings, require_worker_settings


def test_defaults():
    s = Settings(_env_file=None)
    assert s.max_upload_mb == 100
    assert s.max_duration_minutes == 120
    assert s.chunk_seconds == 600
    assert s.chunk_overlap_seconds == 2
    assert s.provider_max_attempts == 4
    assert s.processing_timeout_minutes == 60
    assert s.failed_audio_retention_hours == 24
    assert s.job_retention_days == 7
    assert s.rate_limit_uploads_per_hour == 10
    assert s.rate_limit_requests_per_minute == 120
    assert s.max_active_jobs == 20
    assert s.groq_model == "whisper-large-v3"
    assert s.max_upload_bytes == 100 * 1024 * 1024
    assert s.max_duration_seconds == 7200


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "5")
    monkeypatch.setenv("GROQ_MODEL", "whisper-large-v3-turbo")
    s = Settings(_env_file=None)
    assert s.max_upload_mb == 5
    assert s.groq_model == "whisper-large-v3-turbo"


def test_invalid_value_rejected(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secret_not_in_repr():
    s = Settings(_env_file=None, groq_api_key="gsk_supersecretvalue123")
    assert "gsk_supersecretvalue123" not in repr(s)
    assert "gsk_supersecretvalue123" not in str(s)
    assert "gsk_supersecretvalue123" not in s.model_dump_json()
    assert s.secret_values() == ["gsk_supersecretvalue123"]


def test_worker_requires_api_key():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        require_worker_settings(Settings(_env_file=None))
    require_worker_settings(Settings(_env_file=None, groq_api_key="x"))
