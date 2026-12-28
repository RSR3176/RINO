"""HTTP middleware for request IDs, duration tracking, and request logs."""

from __future__ import annotations

import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from logging_config.context import reset_request_id, set_request_id
from logging_config.logger import get_logger

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_request_logger = None


def _logger():
    global _request_logger
    if _request_logger is None:
        _request_logger = get_logger("rino.request")
    return _request_logger


def generate_request_id() -> str:
    return f"req-{uuid.uuid4().hex}"


def normalize_request_id(raw: str | None) -> str:
    if raw:
        candidate = raw.strip()
        if _REQUEST_ID_RE.fullmatch(candidate):
            return candidate
    return generate_request_id()


class RequestLoggingMiddleware:
    """Assign a request ID, measure duration, and emit a structured access log."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        request_id = normalize_request_id(headers.get("x-request-id"))
        token = set_request_id(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False
        method = scope.get("method", "")
        path = scope.get("path", "")

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message.get("status", 500))
                mutable = MutableHeaders(scope=message)
                mutable[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            _logger().exception(
                "HTTP request failed",
                extra={
                    "method": method,
                    "path": path,
                    "status_code": 500,
                    "duration_ms": duration_ms,
                },
            )
            # ServerErrorMiddleware sits outside user middleware, so emit a 500
            # here to keep X-Request-ID on failed responses.
            if not response_started:
                await send_with_request_id(
                    {
                        "type": "http.response.start",
                        "status": 500,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8")],
                    }
                )
                await send({"type": "http.response.body", "body": b"Internal Server Error"})
                return
            raise
        else:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            level = "warning" if status_code >= 500 else "info"
            getattr(_logger(), level)(
                "HTTP request completed",
                extra={
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
        finally:
            reset_request_id(token)


def add_request_logging(app) -> None:
    """Attach request logging middleware once."""
    already_added = any(
        getattr(middleware, "cls", None) is RequestLoggingMiddleware
        or middleware is RequestLoggingMiddleware
        for middleware in getattr(app, "user_middleware", [])
    )
    if already_added:
        return
    app.add_middleware(RequestLoggingMiddleware)
