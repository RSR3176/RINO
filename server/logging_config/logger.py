"""Centralized application logging configuration."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from logging_config.context import get_request_id
from logging_config.formatter import JsonFormatter

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_LOG_DIRECTORY = BASE_DIR / "logs"
DEFAULT_LOG_FILENAME = "rino.log"
DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 5

CONSOLE_HANDLER_NAME = "rino_console"
FILE_HANDLER_NAME = "rino_file"
_HANDLER_NAMES = {CONSOLE_HANDLER_NAME, FILE_HANDLER_NAME}

_configured = False


class LoggingConfigError(ValueError):
    """Raised when logging environment variables are invalid."""


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        return True


def _parse_log_level(raw: str) -> int:
    level_name = raw.strip().upper()
    level = logging.getLevelNamesMapping().get(level_name)
    if not isinstance(level, int):
        raise LoggingConfigError(
            f"Invalid LOG_LEVEL {raw!r}. Use DEBUG, INFO, WARNING, ERROR, or CRITICAL."
        )
    return level


def _parse_positive_int(name: str, raw: str, *, allow_zero: bool = False) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise LoggingConfigError(f"Invalid {name} {raw!r}. Expected an integer.") from exc
    if value < 0 or (value == 0 and not allow_zero):
        bound = "zero or greater" if allow_zero else "greater than zero"
        raise LoggingConfigError(f"Invalid {name} {raw!r}. Expected an integer {bound}.")
    return value


def load_logging_settings() -> dict:
    """Read logging settings from the environment with development defaults."""
    level = _parse_log_level(os.getenv("LOG_LEVEL", DEFAULT_LOG_LEVEL))
    directory = Path(os.getenv("LOG_DIRECTORY", str(DEFAULT_LOG_DIRECTORY))).expanduser()
    max_bytes = _parse_positive_int(
        "LOG_MAX_BYTES", os.getenv("LOG_MAX_BYTES", str(DEFAULT_MAX_BYTES))
    )
    backup_count = _parse_positive_int(
        "LOG_BACKUP_COUNT",
        os.getenv("LOG_BACKUP_COUNT", str(DEFAULT_BACKUP_COUNT)),
        allow_zero=True,
    )
    return {
        "level": level,
        "directory": directory,
        "filename": DEFAULT_LOG_FILENAME,
        "max_bytes": max_bytes,
        "backup_count": backup_count,
    }


def _remove_rino_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, "name", None) in _HANDLER_NAMES:
            logger.removeHandler(handler)
            handler.close()


def _attach_handler(logger: logging.Logger, handler: logging.Handler) -> None:
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)


def _configure_uvicorn_loggers(level: int) -> None:
    """Route Uvicorn logs through the root handlers and silence duplicate access logs."""
    for name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
        uv_logger.setLevel(level)

    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True


def configure_logging(*, force: bool = False) -> logging.Logger:
    """Configure console and rotating file JSON logging.

    Repeated calls reuse the existing handlers unless ``force`` is True.
    """
    global _configured

    root = logging.getLogger()
    existing = [
        handler
        for handler in root.handlers
        if getattr(handler, "name", None) in _HANDLER_NAMES
    ]
    if _configured and existing and not force:
        return root

    settings = load_logging_settings()
    log_dir: Path = settings["directory"]
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / settings["filename"]
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=settings["max_bytes"],
            backupCount=settings["backup_count"],
            encoding="utf-8",
        )
    except OSError as exc:
        raise LoggingConfigError(
            f"Unable to configure file logging in {log_dir}: {exc}"
        ) from exc

    _remove_rino_handlers(root)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.set_name(CONSOLE_HANDLER_NAME)
    console_handler.setLevel(settings["level"])

    file_handler.set_name(FILE_HANDLER_NAME)
    file_handler.setLevel(settings["level"])

    _attach_handler(root, console_handler)
    _attach_handler(root, file_handler)

    root.setLevel(settings["level"])
    _configure_uvicorn_loggers(settings["level"])
    _configured = True
    return root


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a named logger, configuring logging on first use."""
    if not _configured:
        configure_logging()
    return logging.getLogger(name if name else "rino")


def reset_logging_state() -> None:
    """Remove RINO handlers. Intended for tests."""
    global _configured
    root = logging.getLogger()
    _remove_rino_handlers(root)
    access = logging.getLogger("uvicorn.access")
    access.disabled = False
    access.propagate = True
    _configured = False
