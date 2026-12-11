"""Security middleware: validated request id, security headers, safe 500 responses."""

import logging
import re
import uuid
from urllib.parse import unquote

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import ErrorCode, error_response
from app.log import request_id_var

logger = logging.getLogger(__name__)

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

CSP_API = "default-src 'none'; frame-ancestors 'none'"
CSP_UI = (
    "default-src 'self'; img-src 'self' data:; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
# shortcut: Swagger UI needs its CDN assets and an inline init script, so only /docs and /redoc
# relax the policy; self-host the assets and drop 'unsafe-inline' if this becomes a concern.
CSP_DOCS = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; frame-ancestors 'none'"
)


def _csp_for(path: str) -> str:
    if path.startswith(("/docs", "/redoc")):
        return CSP_DOCS
    if path.startswith(("/api", "/health", "/openapi.json")):
        return CSP_API
    return CSP_UI


def safe_request_id(candidate: str | None) -> str:
    if candidate and REQUEST_ID_RE.fullmatch(candidate):
        return candidate
    return uuid.uuid4().hex


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, enable_hsts: bool = False):
        self.app = app
        self.enable_hsts = enable_hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = safe_request_id(Headers(scope=scope).get("x-request-id"))
        token = request_id_var.set(request_id)
        path = scope["path"]
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = request_id
                h["X-Content-Type-Options"] = "nosniff"
                h["Referrer-Policy"] = "no-referrer"
                h["Content-Security-Policy"] = _csp_for(path)
                if self.enable_hsts:
                    h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            # Stack trace goes to the server log only; the client gets a generic error.
            logger.exception("unhandled error")
            if started:
                raise
            response = error_response(
                ErrorCode.INTERNAL_ERROR, 500, "An internal error occurred.", None
            )
            await response(scope, receive, send_wrapper)
        finally:
            request_id_var.reset(token)


def sanitize_filename(name: str | None) -> str:
    """Display-only filename: no directories, control characters or oversize names.

    Never used in a filesystem path (see app/storage.py).
    """
    name = unquote(name or "")
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip().strip(".")
    return name[:255] or "audio"
