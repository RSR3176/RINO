
# Repository Scanner — Implementation Plan

## Phase 1: Existing Architecture Inspection

1. Inspect the existing repository database model.
2. Inspect the repository_files model and schema.
3. Inspect GitHub authentication and token management.
4. Inspect existing GitHub API client functions.
5. Inspect repository ownership validation.
6. Inspect FastAPI routing and dependency injection.
7. Inspect centralized logging.
8. Identify reusable code before implementing anything.

Deliverable:
A clear implementation map with no duplicated functionality.

## Phase 2: GitHub Integration

1. Implement or reuse a GitHub API client.
2. Retrieve repository metadata.
3. Identify the default branch.
4. Retrieve the latest commit SHA.
5. Retrieve the repository tree recursively.
6. Handle GitHub API errors and rate limits.

Deliverable:
Repository metadata and file tree retrieval.

## Phase 3: File Filtering

1. Define supported file extensions.
2. Define ignored directories.
3. Implement file-size restrictions.
4. Exclude binary files.
5. Handle symlinks and generated files.

Deliverable:
A clean list of candidate source files.

## Phase 4: Content Extraction

1. Retrieve supported file contents.
2. Decode text safely.
3. Preserve repository-relative paths.
4. Calculate content hashes.
5. Handle individual file failures.

Deliverable:
Structured file information ready for storage.

## Phase 5: Database Integration

1. Reuse the existing repository_files model.
2. Implement insert/update logic.
3. Prevent duplicate records.
4. Handle changed files.
5. Handle deleted files safely.
6. Track scan status and statistics.

Deliverable:
Persistent repository file inventory.

## Phase 6: API Integration

Implement:

POST /repositories/{repository_id}/scan

GET /repositories/{repository_id}/scan/status

GET /repositories/{repository_id}/files

Integrate with existing authentication and authorization.

Deliverable:
Working scanner API.

## Phase 7: Testing

1. Unit tests for filtering.
2. Unit tests for content extraction.
3. Mock GitHub API tests.
4. Database integration tests.
5. API tests.
6. Failure and partial-scan tests.

Deliverable:
Verified scanner implementation.

## Phase 8: Documentation

1. Update tasks.md.
2. Document scanner configuration.
3. Document API endpoints.
4. Document scan status behavior.
5. Document known limitations.

## Implementation Constraints

- Follow the existing project architecture.
- Use existing SQLAlchemy patterns.
- Do not use pandas or to_sql().
- Do not duplicate GitHub authentication.
- Do not introduce a new logging framework.
- Do not modify unrelated modules.
- Do not implement the agent harness.
- Do not commit or push changes automatically.
