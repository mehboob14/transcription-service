"""Application factory (run with `uvicorn --factory app.main:create_app`)."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import health, transcriptions, ui
from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.errors import register_error_handlers
from app.log import configure_logging
from app.security import SecurityMiddleware


def _description(s: Settings) -> str:
    return (
        "Upload audio, get a timestamped transcript.\n\n"
        "**Retention:** uploaded audio is deleted as soon as a job completes (audio of a failed "
        f"job is kept {s.failed_audio_retention_hours} hours so it can be retried). Jobs and "
        f"transcripts are deleted {s.job_retention_days} days after creation.\n\n"
        '**Errors:** every error uses `{"error": {"code", "message", "details"}}`. '
        "Undefined methods (for example listing jobs) return 405 `METHOD_NOT_ALLOWED`; "
        "limits return 429 `RATE_LIMITED` or 503 `QUEUE_FULL` with `Retry-After`."
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.secret_values())

    app = FastAPI(
        title="Audio Transcription Service",
        version="0.1.0",
        description=_description(settings),
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings)
    app.state.session_factory = make_session_factory(app.state.engine)

    register_error_handlers(app)
    # No CORS middleware on purpose: cross-origin requests are not enabled.
    app.add_middleware(SecurityMiddleware, enable_hsts=settings.enable_hsts)
    app.include_router(health.router)
    app.include_router(transcriptions.router)
    app.include_router(ui.router)
    app.mount("/static", StaticFiles(directory=ui.WEB / "static"), name="static")
    return app
