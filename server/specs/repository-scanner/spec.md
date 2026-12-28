
# Repository Scanner — Specification

## 1. Overview

The Repository Scanner is responsible for scanning GitHub repositories
connected to a user's RINO account.

It retrieves repository files, filters irrelevant files, extracts
supported file contents and stores the resulting file records in
PostgreSQL.

This is the first stage of RINO's code-understanding pipeline.

## 2. Objectives

- Retrieve repository information using the existing GitHub integration.
- Identify the repository's default branch.
- Traverse the repository directory structure recursively.
- Identify supported source-code and configuration files.
- Exclude unnecessary directories and unsupported files.
- Retrieve file contents.
- Store file metadata and content in repository_files.
- Support repeated scans without creating duplicate records.
- Handle GitHub API errors and incomplete scans safely.

## 3. Functional Requirements

### FR-01: Repository Validation

- Verify that the requested repository belongs to the authenticated user.
- Verify that the user has access to the repository.
- Use the existing repository and GitHub account records.
- Do not accept arbitrary repository URLs as a substitute for
  repository ownership validation.

### FR-02: Repository Metadata

Retrieve:
- Repository ID
- Repository name
- Owner
- Default branch
- Latest commit SHA where available

### FR-03: File Discovery

- Retrieve the repository's file tree recursively.
- Use GitHub's Git Trees API or an equivalent existing integration.
- Handle pagination where applicable.
- Identify files using their paths and metadata.
- Do not download directory contents individually when a recursive
  tree endpoint can provide the required information.

### FR-04: File Filtering

Include common source-code and configuration formats.

Initial supported extensions:

.py, .js, .jsx, .ts, .tsx, .java, .c, .cpp, .h, .hpp,
.go, .rs, .php, .rb, .swift, .kt, .kts, .cs, .sql,
.html, .css, .scss, .json, .yaml, .yml, .toml, .xml,
.md, .sh, .dockerfile, .ipynb

Exclude directories such as:

.git/
node_modules/
venv/
.venv/
__pycache__/
dist/
build/
coverage/
.next/
vendor/

Additional rules:

- Exclude binary files.
- Exclude files exceeding the configured maximum file size.
- Exclude generated and dependency files where appropriate.
- Do not follow symlinks.
- Make filtering configurable rather than scattering rules
  throughout the scanner.

### FR-05: File Content Extraction

- Retrieve the content of supported files.
- Decode text safely.
- Handle invalid encodings without crashing the entire scan.
- Preserve the original repository-relative file path.
- Do not execute scanned code.
- Do not modify repository files.

### FR-06: Database Storage

Store the discovered file records in the existing repository_files table.

The implementation must first inspect the actual SQLAlchemy model
and database schema.

Do not assume column names or introduce duplicate tables.

Store, where supported by the existing schema:

- Repository reference
- File path
- File name
- File extension
- File size
- File content
- Content hash
- Latest scanned commit SHA
- Scan timestamp

Use SQLAlchemy and the existing database session patterns.

Do not use pandas or to_sql().

### FR-07: Duplicate Prevention

- Identify records using the repository and file path.
- Update existing records when file contents change.
- Avoid inserting duplicate records during rescans.
- Detect deleted files and mark or remove stale records using
  a safe, consistent strategy.
- Do not delete existing records if a scan fails or is incomplete.

### FR-08: Scan Status

Track scan states:

- PENDING
- IN_PROGRESS
- COMPLETED
- PARTIALLY_COMPLETED
- FAILED

Record useful scan metadata, including start time, completion time,
file counts and error information.

Reuse existing database fields if available. Propose a migration
only when necessary.

### FR-09: Error Handling

Handle:

- Invalid repository IDs.
- Unauthorized repository access.
- Expired GitHub access tokens.
- GitHub API rate limits.
- Network failures.
- Missing branches.
- Missing or deleted files.
- Unsupported encodings.
- Files exceeding size limits.
- Partial scan failures.

Log errors through the centralized RINO logging system.

Never log access tokens or file contents.

## 4. API Requirements

Implement endpoints consistent with the existing FastAPI architecture.

Suggested endpoints:

POST /repositories/{repository_id}/scan
GET  /repositories/{repository_id}/scan/status
GET  /repositories/{repository_id}/files

Requirements:

- Apply existing authentication and ownership checks.
- Validate request parameters.
- Return structured responses.
- Avoid exposing GitHub access tokens.
- Follow existing API response conventions.

## 5. Non-Functional Requirements

- Modular and maintainable implementation.
- Efficient API usage.
- Safe file-size limits.
- No execution of repository code.
- No exposure of credentials or secrets.
- Use centralized logging.
- Support large repositories without loading every file into memory.
- Keep database operations efficient.
- Handle incomplete scans safely.

## 6. Testing Requirements

Test:

- Valid repository scanning.
- Invalid repository IDs.
- Unauthorized access.
- Recursive file discovery.
- Supported and unsupported extensions.
- Ignored directories.
- Oversized files.
- Binary files.
- Content extraction.
- Duplicate prevention.
- Changed file updates.
- Deleted file handling.
- GitHub API failures.
- Partial scan failures.
- Scan status transitions.

Use mocked GitHub API responses for automated tests.
Do not depend on a real GitHub repository in unit tests.

## 7. Out of Scope

- Code chunking.
- Embedding generation.
- Vector databases.
- RAG retrieval.
- AI-based code analysis.
- Autonomous code modifications.
- Agent harness.

These will be implemented as separate features.
