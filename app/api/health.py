import logging

import redis
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


def _check_db(request: Request) -> bool:
    try:
        with request.app.state.session_factory() as session:
            session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("health: database check failed")
        return False


def _check_queue(request: Request) -> bool:
    try:
        client = redis.Redis.from_url(
            request.app.state.settings.redis_url, socket_connect_timeout=2, socket_timeout=2
        )
        return bool(client.ping())
    except Exception:
        logger.warning("health: queue check failed")
        return False


@router.get("/health", summary="Liveness and dependency check")
def health(request: Request):
    failing = [
        name for name, ok in (("database", _check_db(request)), ("queue", _check_queue(request)))
        if not ok
    ]
    if failing:
        return JSONResponse({"status": "unavailable", "failing": failing}, status_code=503)
    return {"status": "ok"}
