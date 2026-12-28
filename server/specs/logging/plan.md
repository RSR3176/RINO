# RINO Logging — Implementation Plan

## 1. Architecture

Use Python's built-in logging module as the foundation.

The implementation should be independent of external logging services.

## 2. Module Responsibilities

### logger.py

- Configure application logging.
- Create console handlers.
- Create rotating file handlers.
- Provide a reusable get_logger() function.
- Prevent duplicate handlers.

### formatter.py

- Convert log records into JSON.
- Format UTC timestamps.
- Include exception information.
- Redact sensitive structured fields.

### middleware.py

- Generate or validate request IDs.
- Measure HTTP request duration.
- Log request completion and failures.
- Return X-Request-ID in response headers.
- Maintain request-specific context.

### __init__.py

- Export the public logging interface.

## 3. Dependencies

Prefer Python standard library modules:

- logging
- logging.handlers
- json
- datetime
- pathlib
- uuid
- time
- contextvars
- os

Reuse the existing FastAPI and Starlette dependencies for middleware.

## 4. Configuration

Support environment variables:

- LOG_LEVEL
- LOG_DIRECTORY
- LOG_MAX_BYTES
- LOG_BACKUP_COUNT

Provide sensible development defaults.

## 5. Integration

Configure logging during application startup.

Integrate request logging with the existing FastAPI application.

Inspect existing logging and middleware before making changes.

Reuse or consolidate existing functionality instead of creating duplicate logging systems.

## 6. Testing

Use pytest and temporary directories.

Test:

- Logger initialization.
- JSON formatting.
- File creation.
- Log rotation.
- Sensitive field redaction.
- Request ID propagation.
- HTTP request duration.
- Exception logging.
- Duplicate handler prevention.

## 7. Constraints

- Do not modify authentication behavior.
- Do not modify database schemas.
- Do not implement the agent harness.
- Do not introduce external logging services.
- Do not log credentials or request bodies.
- Preserve existing application functionality.