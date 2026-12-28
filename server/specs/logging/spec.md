# RINO — Centralized Logging

## 1. Objective

Implement a centralized, reusable logging infrastructure for RINO's backend.

All existing and future modules should be able to use a consistent logging interface.

## 2. Scope

The logging infrastructure must support:

- Centralized logger configuration.
- Structured JSON logging.
- Console and file logging.
- Log rotation.
- Configurable logging levels.
- Request ID tracking.
- HTTP request duration tracking.
- Exception logging.
- Sensitive information protection.

## 3. Logging Levels

| Level | Purpose |
|---|---|
| DEBUG | Detailed development information |
| INFO | Normal application events |
| WARNING | Unexpected but recoverable conditions |
| ERROR | Failed operations |
| CRITICAL | Severe application failures |

## 4. Log Format

Every structured log must contain:

- timestamp
- level
- logger_name
- message
- request_id, when available
- module
- exception details, when applicable

Example:

```json
{
    "timestamp": "2026-12-23T08:00:00Z",
    "level": "INFO",
    "logger_name": "server.indexing.scanner",
    "module": "scanner",
    "message": "Repository scan completed",
    "request_id": "req-123"
}
```

## 5. Log Storage

- Store application logs inside server/logs/.
- Use rino.log as the primary log file.
- Support rotating log files.
- Default maximum file size: 10 MB.
- Default backup count: 5.
- Allow configuration through environment variables.
- Exclude generated logs from Git.

## 6. Request Logging

Every HTTP request must have a request ID.

Request logs must include:

- Request ID.
- HTTP method.
- Request path.
- Response status code.
- Request duration in milliseconds.

Return the request ID through the X-Request-ID response header.

Do not log request or response bodies by default.

## 7. Sensitive Information Protection

The logging system must not expose:

- Passwords.
- Authentication tokens.
- GitHub access tokens.
- API keys.
- Authorization headers.
- Cookies.
- Database credentials.

Use redaction for sensitive structured fields.

Developers must avoid passing secrets directly into log messages.

## 8. Error Handling

- Support exception stack traces.
- Avoid duplicate log handlers.
- Avoid duplicate request logging.
- Handle logging configuration errors clearly.

## 9. Out of Scope

- Grafana integration.
- Loki integration.
- Grafana Alloy integration.
- Agent harness.
- Database-based log storage.
- Frontend logging.

## 10. Acceptance Criteria

- Logs appear in the terminal.
- Logs are written to the configured file.
- Each JSON log entry is valid JSON.
- Log rotation works correctly.
- Request IDs are generated and returned.
- Request duration is recorded.
- Exceptions include stack traces.
- Sensitive structured fields are redacted.
- Repeated configuration does not duplicate logs.
- Logging tests run without PostgreSQL or external APIs.