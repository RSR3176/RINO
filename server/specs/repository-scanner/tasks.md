# Repository Scanner — Tasks

## Phase 1: Architecture Inspection

- [x] Inspect repository database models.
- [x] Inspect repository_files schema.
- [x] Inspect GitHub authentication.
- [x] Inspect existing GitHub API integration.
- [x] Inspect repository ownership validation.
- [x] Inspect FastAPI routes and dependencies.
- [x] Inspect centralized logging.
- [x] Document reusable components.

## Phase 2: GitHub Integration

- [x] Implement/reuse GitHub API client.
- [x] Retrieve repository metadata.
- [x] Retrieve default branch.
- [x] Retrieve latest commit SHA.
- [x] Retrieve recursive repository tree.
- [x] Handle API rate limits.
- [x] Handle network and authorization errors.

## Phase 3: File Filtering

- [x] Define supported extensions.
- [x] Define ignored directories.
- [x] Implement maximum file-size configuration.
- [x] Exclude binary files.
- [x] Exclude symlinks.
- [x] Test filtering behavior.

## Phase 4: Content Extraction

- [x] Fetch supported file contents.
- [x] Decode file contents safely.
- [x] Preserve file paths.
- [x] Calculate content hashes.
- [x] Handle individual file failures.

## Phase 5: Database Integration

- [x] Inspect and reuse repository_files model.
- [x] Implement file insertion.
- [x] Implement file updates.
- [x] Prevent duplicate records.
- [x] Handle deleted files safely.
- [x] Implement scan status tracking.
- [x] Store scan statistics.

## Phase 6: API Integration

- [x] Implement repository scan endpoint.
- [x] Implement scan status endpoint.
- [x] Implement repository files endpoint.
- [x] Add authentication checks.
- [x] Add repository ownership checks.
- [x] Validate API responses.

## Phase 7: Testing

- [x] Test repository validation.
- [x] Test recursive file discovery.
- [x] Test file filtering.
- [x] Test content extraction.
- [x] Test duplicate prevention.
- [x] Test file updates.
- [x] Test deleted file handling.
- [x] Test partial failures.
- [x] Test scan status transitions.
- [x] Test API endpoints.

## Phase 8: Documentation

- [x] Document scanner architecture.
- [x] Document configuration.
- [x] Document API endpoints.
- [x] Document error handling.
- [x] Update this task list.

## Completion Criteria

- [x] All required functionality implemented.
- [x] Existing tests pass.
- [x] New tests pass.
- [x] No unrelated database changes.
- [x] No credentials exposed in logs.
- [x] No duplicate GitHub integration.
- [x] No automatic commits or pushes.

## Implementation decisions that differ from the original spec

1. **API paths.** Existing RINO routes use `/repos/{id}`, not `/repositories/{id}`. Scanner endpoints follow that convention:
   - `POST /repos/{id}/scan`
   - `GET /repos/{id}/scan/status`
   - `GET /repos/{id}/files`

2. **SQLAlchemy model was missing.** `repository_files` existed only in `schema.sql`. A matching `RepositoryFile` model was added. No duplicate table was introduced.

3. **Missing columns.** The original table had no `content` or `commit_sha`. Those columns were added because the spec requires stored file content and the latest scanned commit SHA. `last_indexed_at` is reused as the scan timestamp.

4. **Scan status table.** `repositories.status` is already `Connected | Paused`, so it cannot store scan state. A new `repository_scans` table records PENDING / IN_PROGRESS / COMPLETED / PARTIALLY_COMPLETED / FAILED plus counts and error text.

5. **Working branch.** Scans use `repositories.branch` (the branch RINO works on), which defaults to GitHub's `default_branch`. The default branch is still refreshed from GitHub at scan start.

6. **Dockerfile names.** The spec lists `.dockerfile`. Real Dockerfiles are usually extensionless, so files named `Dockerfile` / `Containerfile` are also included.

7. **File list omits content.** `GET /repos/{id}/files` returns metadata only, with pagination. Contents stay in the database for later chunking and are not sent in the list response.

8. **Stale-file deletion.** Deleted files are removed only after a `COMPLETED` scan. `FAILED` and `PARTIALLY_COMPLETED` scans never delete existing `repository_files` rows.

9. **Background execution.** `POST /scan` returns `202` with `PENDING` and runs the scan in a background task so large repositories do not block the request. Clients poll `/scan/status`.

## Known limitations

- Code chunking, embeddings, RAG, and the agent harness are out of scope.
- Existing PostgreSQL databases created from the old `schema.sql` need a process restart so `init_db()` can create `repository_scans` and add `content` / `commit_sha`. `schema.sql` remains the full reset script.
- GitHub unauthenticated rate limits still apply when the user connected with a username only.
- The files endpoint does not return file contents.
