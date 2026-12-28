"""JSON log formatter with UTC timestamps and sensitive-field redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from logging_config.context import get_request_id

REDACTED = "[REDACTED]"

# Keys whose values must never appear in structured logs.
_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|secret|token|api[_-]?key|authorization|"
    r"cookie|credential|database[_-]?url|dsn|private[_-]?key)",
    re.IGNORECASE,
)

# Best-effort redaction when secrets are accidentally interpolated into messages.
_MESSAGE_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)(\S+)"),
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._\-+=/]+)"),
    re.compile(
        r"(?i)((?:password|passwd|pwd|token|api[_-]?key|secret|cookie|"
        r"access[_-]?token|refresh[_-]?token|github[_-]?token)\s*[:=]\s*)([^\s,;]+)"
    ),
)

_RESERVED_RECORD_ATTRS = {
    "name",
    "msg",
    "args",
    "created",
    "relativeCreated",
    "thread",
    "threadName",
    "processName",
    "process",
    "pathname",
    "filename",
    "module",
    "exc_info",
    "exc_text",
    "stack_info",
    "lineno",
    "funcName",
    "levelname",
    "levelno",
    "msecs",
    "message",
    "asctime",
    "taskName",
    "request_id",
}


def is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY_RE.search(str(key)))


def redact_value(key: str, value: Any) -> Any:
    if is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(key, item) for item in value]
    return value


def redact_message(message: str) -> str:
    redacted = message
    for pattern in _MESSAGE_PATTERNS:
        redacted = pattern.sub(rf"\1{REDACTED}", redacted)
    return redacted


def format_timestamp(created: float) -> str:
    dt = datetime.fromtimestamp(created, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(dt.microsecond / 1000):03d}Z"


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": format_timestamp(record.created),
            "level": record.levelname,
            "logger_name": record.name,
            "module": record.module,
            "message": redact_message(record.getMessage()),
        }

        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id

        extras = {
            key: redact_value(key, value)
            for key, value in record.__dict__.items()
            if key not in _RESERVED_RECORD_ATTRS and not key.startswith("_")
        }
        payload.update(extras)

        if record.exc_info:
            exc_type, exc_value, _ = record.exc_info
            payload["exception"] = {
                "type": getattr(exc_type, "__name__", str(exc_type)),
                "message": redact_message(str(exc_value)) if exc_value else "",
                "traceback": redact_message(self.formatException(record.exc_info)),
            }
        elif record.exc_text:
            payload["exception"] = {"traceback": redact_message(record.exc_text)}

        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)

        return json.dumps(payload, default=str, ensure_ascii=False)
