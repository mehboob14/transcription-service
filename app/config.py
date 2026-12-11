"""Central configuration. The only module that reads environment variables / secrets."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastructure
    data_dir: Path = Path("data")
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"
    enable_hsts: bool = False  # set true behind HTTPS in production

    # Provider (secret: only the worker needs it)
    groq_api_key: SecretStr | None = None
    groq_model: str = "whisper-large-v3"

    # Upload and audio limits
    max_upload_mb: int = Field(100, ge=1)
    max_duration_minutes: int = Field(120, ge=1)
    ffprobe_timeout_seconds: int = Field(15, ge=1)

    # Long-audio processing
    chunk_seconds: int = Field(600, ge=30)
    chunk_overlap_seconds: int = Field(2, ge=0)

    # Jobs
    provider_max_attempts: int = Field(4, ge=1)
    processing_timeout_minutes: int = Field(60, ge=1)
    worker_concurrency: int = Field(2, ge=1)
    max_active_jobs: int = Field(20, ge=1)

    # Retention
    failed_audio_retention_hours: int = Field(24, ge=1)
    job_retention_days: int = Field(7, ge=1)

    # Abuse limits (per client IP)
    rate_limit_uploads_per_hour: int = Field(10, ge=1)
    rate_limit_requests_per_minute: int = Field(120, ge=1)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_duration_seconds(self) -> int:
        return self.max_duration_minutes * 60

    def secret_values(self) -> list[str]:
        """Plain secret values, used only to redact them from logs."""
        return [self.groq_api_key.get_secret_value()] if self.groq_api_key else []


@lru_cache
def get_settings() -> Settings:
    return Settings()


def require_worker_settings(settings: Settings) -> None:
    """The worker calls the provider, so it must have the API key."""
    if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value():
        raise RuntimeError("Missing required setting: GROQ_API_KEY")
