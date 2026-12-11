import pytest

from app import worker
from app.config import Settings


def test_worker_refuses_to_start_without_key(monkeypatch):
    monkeypatch.setattr(worker, "settings", Settings(_env_file=None))
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        worker._require_key_at_startup()


def test_worker_starts_with_key(monkeypatch):
    monkeypatch.setattr(worker, "settings", Settings(_env_file=None, groq_api_key="k"))
    worker._require_key_at_startup()


def test_web_app_starts_without_key(settings):
    from app.main import create_app

    assert settings.groq_api_key is None
    create_app(settings)
