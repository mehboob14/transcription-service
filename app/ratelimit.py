"""Per-IP fixed-window counters in the existing Redis, plus the active-job cap."""

import logging
import time

import redis
from fastapi import Request

from app import jobs
from app.config import Settings
from app.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)


def get_redis(settings: Settings) -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


def _wait(seconds: int) -> str:
    if seconds < 90:
        return "about a minute" if seconds > 45 else f"{seconds} seconds"
    minutes = -(-seconds // 60)
    return f"{minutes} minutes"


def _hit(settings: Settings, kind: str, ip: str, window: int, limit: int) -> None:
    now = int(time.time())
    key = f"rl:{kind}:{ip}:{now // window}"
    try:
        client = get_redis(settings)
        count = client.incr(key)
        if count == 1:
            client.expire(key, window)
    except redis.RedisError:
        # shortcut: fail open (queue is down too anyway); fail closed if abuse appears
        logger.warning("rate limit check skipped: redis unavailable")
        return
    if count > limit:
        logger.warning("rate limited: %s", kind)
        wait = window - now % window
        what = f"{limit} uploads per hour" if kind == "upload" else f"{limit} requests per minute"
        raise AppError(
            ErrorCode.RATE_LIMITED,
            429,
            f"You've reached the limit of {what}. Please try again in {_wait(wait)}.",
            headers={"Retry-After": str(wait)},
        )


def client_ip(request: Request) -> str:
    # Uvicorn --proxy-headers rewrites this from X-Forwarded-For only for trusted proxies.
    return request.client.host if request.client else "unknown"


def limit_requests(request: Request) -> None:
    """Dependency: API requests per minute per IP."""
    s = request.app.state.settings
    _hit(s, "req", client_ip(request), 60, s.rate_limit_requests_per_minute)


def limit_uploads(request: Request) -> None:
    s = request.app.state.settings
    _hit(s, "upload", client_ip(request), 3600, s.rate_limit_uploads_per_hour)


def check_capacity(session, settings: Settings) -> None:
    if jobs.count_active(session) >= settings.max_active_jobs:
        raise AppError(
            ErrorCode.QUEUE_FULL,
            503,
            "The service is busy. Please try again shortly.",
            headers={"Retry-After": "60"},
        )
