"""Logging infrastructure tests. No PostgreSQL or external APIs required."""

import asyncio
import io
import json
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from logging_config import (
    LoggingConfigError,
    RequestLoggingMiddleware,
    configure_logging,
    get_logger,
    reset_logging_state,
)
from logging_config.formatter import JsonFormatter, redact_message, redact_value


@pytest.fixture()
def log_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("LOG_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("LOG_MAX_BYTES", "10485760")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "5")
    reset_logging_state()
    configure_logging(force=True)
    yield tmp_path
    reset_logging_state()


def _read_logs(log_dir: Path) -> list[dict]:
    path = log_dir / "rino.log"
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _flush_handlers():
    for handler in logging.getLogger().handlers:
        handler.flush()


def _make_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/ping")
    def ping():
        get_logger("rino.test").info("pong")
        return {"ok": True}

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    @app.post("/echo")
    def echo(payload: dict):
        return {"received": True}

    return app


def test_console_logging(log_dir):
    console = next(
        handler
        for handler in logging.getLogger().handlers
        if handler.name == "rino_console"
    )
    buffer = io.StringIO()
    console.stream = buffer
    logger = get_logger("rino.test.console")
    logger.info("console-check")
    _flush_handlers()
    payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
    assert payload["message"] == "console-check"
    assert payload["logger_name"] == "rino.test.console"
    assert isinstance(console.formatter, JsonFormatter)


def test_file_logging(log_dir):
    logger = get_logger("rino.test.file")
    logger.info("file-check")
    _flush_handlers()
    records = _read_logs(log_dir)
    assert any(record["message"] == "file-check" for record in records)
    assert (log_dir / "rino.log").exists()


def test_json_validity_and_required_fields(log_dir):
    logger = get_logger("rino.test.json")
    logger.warning("structured")
    _flush_handlers()
    record = next(r for r in _read_logs(log_dir) if r["message"] == "structured")
    for field in ("timestamp", "level", "logger_name", "module", "message"):
        assert field in record
    assert record["level"] == "WARNING"
    assert record["timestamp"].endswith("Z")
    json.dumps(record)


def test_log_rotation(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("LOG_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("LOG_MAX_BYTES", "300")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "2")
    reset_logging_state()
    configure_logging(force=True)
    logger = get_logger("rino.test.rotate")
    for i in range(40):
        logger.info("rotation-line-%s-%s", i, "x" * 40)
    _flush_handlers()
    rotated = list(tmp_path.glob("rino.log*"))
    reset_logging_state()
    assert (tmp_path / "rino.log").exists()
    assert len(rotated) > 1


def test_sensitive_field_redaction(log_dir):
    logger = get_logger("rino.test.redact")
    logger.info(
        "login attempt",
        extra={
            "password": "super-secret",
            "authorization": "Bearer abc.def",
            "github_token": "ghp_secret",
            "api_key": "key-123",
            "cookie": "session=abc",
            "username": "soumya",
            "nested": {"access_token": "tok", "safe": "ok"},
        },
    )
    logger.info("Authorization: Bearer leaked-token password=hunter2")
    _flush_handlers()
    records = _read_logs(log_dir)
    structured = next(r for r in records if r["message"] == "login attempt")
    assert structured["password"] == "[REDACTED]"
    assert structured["authorization"] == "[REDACTED]"
    assert structured["github_token"] == "[REDACTED]"
    assert structured["api_key"] == "[REDACTED]"
    assert structured["cookie"] == "[REDACTED]"
    assert structured["username"] == "soumya"
    assert structured["nested"]["access_token"] == "[REDACTED]"
    assert structured["nested"]["safe"] == "ok"
    leaked = next(r for r in records if "Authorization" in r["message"] or "password=" in r["message"])
    assert "leaked-token" not in leaked["message"]
    assert "hunter2" not in leaked["message"]
    raw = (log_dir / "rino.log").read_text(encoding="utf-8")
    assert "super-secret" not in raw
    assert "ghp_secret" not in raw
    assert "hunter2" not in raw


def test_redact_helpers():
    assert redact_value("password", "x") == "[REDACTED]"
    assert redact_value("username", "soumya") == "soumya"
    assert "secret-token" not in redact_message("Bearer secret-token")


def test_exception_logging(log_dir):
    logger = get_logger("rino.test.exc")
    try:
        raise ValueError("broken scanner")
    except ValueError:
        logger.exception("scan failed")
    _flush_handlers()
    record = next(r for r in _read_logs(log_dir) if r["message"] == "scan failed")
    assert record["level"] == "ERROR"
    assert record["exception"]["type"] == "ValueError"
    assert "broken scanner" in record["exception"]["message"]
    assert "ValueError" in record["exception"]["traceback"]
    assert "Traceback" in record["exception"]["traceback"]


def test_duplicate_handler_prevention(log_dir):
    configure_logging()
    configure_logging()
    configure_logging(force=True)
    root = logging.getLogger()
    names = [handler.name for handler in root.handlers if handler.name]
    assert names.count("rino_console") == 1
    assert names.count("rino_file") == 1

    logger = get_logger("rino.test.dup")
    logger.info("once-only")
    _flush_handlers()
    matches = [r for r in _read_logs(log_dir) if r["message"] == "once-only"]
    assert len(matches) == 1


def test_invalid_log_level(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")
    reset_logging_state()
    with pytest.raises(LoggingConfigError, match="Invalid LOG_LEVEL"):
        configure_logging(force=True)
    reset_logging_state()


def test_request_id_generation_and_header(log_dir):
    app = _make_app()
    with TestClient(app) as client:
        response = client.get("/ping")
    assert response.status_code == 200
    request_id = response.headers["x-request-id"]
    assert request_id.startswith("req-")
    _flush_handlers()
    records = _read_logs(log_dir)
    ping = next(r for r in records if r["message"] == "pong")
    access = next(r for r in records if r["message"] == "HTTP request completed")
    assert ping["request_id"] == request_id
    assert access["request_id"] == request_id
    assert access["method"] == "GET"
    assert access["path"] == "/ping"
    assert access["status_code"] == 200
    assert isinstance(access["duration_ms"], (int, float))
    assert access["duration_ms"] >= 0


def test_request_id_propagation(log_dir):
    app = _make_app()
    with TestClient(app) as client:
        response = client.get("/ping", headers={"X-Request-ID": "client-req-42"})
    assert response.headers["x-request-id"] == "client-req-42"
    _flush_handlers()
    access = next(r for r in _read_logs(log_dir) if r["message"] == "HTTP request completed")
    assert access["request_id"] == "client-req-42"


def test_invalid_request_id_is_replaced(log_dir):
    app = _make_app()
    with TestClient(app) as client:
        response = client.get("/ping", headers={"X-Request-ID": "bad id with spaces"})
    assert response.headers["x-request-id"] != "bad id with spaces"
    assert response.headers["x-request-id"].startswith("req-")


def test_failed_request_logging(log_dir):
    app = _make_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == 500
    assert response.headers["x-request-id"].startswith("req-")
    _flush_handlers()
    record = next(r for r in _read_logs(log_dir) if r["message"] == "HTTP request failed")
    assert record["path"] == "/boom"
    assert record["status_code"] == 500
    assert "duration_ms" in record
    assert "RuntimeError" in record["exception"]["traceback"]
    assert "kaboom" in record["exception"]["traceback"]


def test_request_bodies_are_not_logged(log_dir):
    app = _make_app()
    with TestClient(app) as client:
        response = client.post(
            "/echo",
            json={"password": "correct-horse", "github_token": "ghp_should_not_log"},
        )
    assert response.status_code == 200
    _flush_handlers()
    raw = (log_dir / "rino.log").read_text(encoding="utf-8")
    assert "correct-horse" not in raw
    assert "ghp_should_not_log" not in raw
    access = next(r for r in _read_logs(log_dir) if r.get("path") == "/echo")
    assert access["method"] == "POST"
    assert "body" not in access


def test_concurrent_request_isolation(log_dir):
    app = _make_app()

    async def _run():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            responses = await asyncio.gather(
                *[client.get("/ping", headers={"X-Request-ID": f"req-concurrent-{i}"}) for i in range(12)]
            )
        return responses

    responses = asyncio.run(_run())
    ids = [response.headers["x-request-id"] for response in responses]
    assert ids == [f"req-concurrent-{i}" for i in range(12)]
    _flush_handlers()
    pongs = [r for r in _read_logs(log_dir) if r["message"] == "pong"]
    assert {r["request_id"] for r in pongs} == set(ids)


def test_json_formatter_includes_request_id_from_record():
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="rino.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-from-record"
    payload = json.loads(formatter.format(record))
    assert payload["request_id"] == "req-from-record"
    assert payload["module"] == "test_logging"
