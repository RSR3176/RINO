"""Repository scanner: discover, filter, extract, and persist source files."""

from __future__ import annotations

import asyncio
import base64
import hashlib
from typing import Optional

from sqlalchemy.orm import Session

import config
from database import Repository, RepositoryFile, RepositoryScan, SessionLocal, User, utcnow
from github_client import GitHubError
from logging_config import get_logger
from routers.github import client_for
from scanner_filters import (
    file_extension,
    file_name,
    is_binary_bytes,
    language_for,
    max_file_bytes,
    skip_reason,
)

logger = get_logger("server.indexing.scanner")

ACTIVE_STATUSES = frozenset({"PENDING", "IN_PROGRESS"})
TERMINAL_STATUSES = frozenset({"COMPLETED", "PARTIALLY_COMPLETED", "FAILED"})


class ScanError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def latest_scan(db: Session, repository_id: int) -> Optional[RepositoryScan]:
    return (
        db.query(RepositoryScan)
        .filter(RepositoryScan.repository_id == repository_id)
        .order_by(RepositoryScan.id.desc())
        .first()
    )


def start_scan(db: Session, repo: Repository) -> RepositoryScan:
    current = latest_scan(db, repo.id)
    if current and current.status in ACTIVE_STATUSES:
        raise ScanError("A scan is already in progress for this repository.", 409)

    scan = RepositoryScan(
        repository_id=repo.id,
        status="PENDING",
        branch=repo.branch or repo.default_branch,
        created_at=utcnow(),
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    logger.info(
        "Repository scan queued",
        extra={"repository_id": repo.id, "scan_id": scan.id, "branch": scan.branch},
    )
    return scan


def run_scan_job(scan_id: int, user_id: int) -> None:
    """Background entry point. Opens its own DB session."""
    db = SessionLocal()
    try:
        asyncio.run(_run_scan(db, scan_id, user_id))
    except Exception:
        logger.exception(
            "Repository scan crashed",
            extra={"scan_id": scan_id, "user_id": user_id},
        )
        _fail_scan(db, scan_id, "Scan failed unexpectedly.")
    finally:
        db.close()


def _fail_scan(db: Session, scan_id: int, message: str) -> None:
    scan = db.query(RepositoryScan).filter(RepositoryScan.id == scan_id).first()
    if scan is None or scan.status in TERMINAL_STATUSES:
        return
    scan.status = "FAILED"
    scan.error_message = message
    scan.completed_at = utcnow()
    db.commit()


async def _run_scan(db: Session, scan_id: int, user_id: int) -> None:
    scan = db.query(RepositoryScan).filter(RepositoryScan.id == scan_id).first()
    if scan is None:
        return
    repo = db.query(Repository).filter(Repository.id == scan.repository_id).first()
    user = db.query(User).filter(User.id == user_id).first()
    if repo is None or user is None:
        _fail_scan(db, scan_id, "Repository or user no longer exists.")
        return

    scan.status = "IN_PROGRESS"
    scan.started_at = utcnow()
    db.commit()
    logger.info(
        "Repository scan started",
        extra={"repository_id": repo.id, "scan_id": scan.id, "full_name": repo.full_name},
    )

    gh = client_for(user)
    try:
        remote = await gh.get_repo(repo.full_name)
        default_branch = remote.get("default_branch") or repo.default_branch or "main"
        repo.default_branch = default_branch
        branch = repo.branch or default_branch
        scan.branch = branch

        commit_sha = await gh.get_commit_sha(repo.full_name, branch)
        scan.commit_sha = commit_sha
        db.commit()

        entries, complete = await gh.list_tree_entries(repo.full_name, commit_sha)
        if not complete:
            raise GitHubError(502, "Repository tree listing was incomplete.")

        blobs = [e for e in entries if e.get("type") == "blob"]
        scan.files_discovered = len(blobs)

        eligible: list[dict] = []
        skipped = 0
        for entry in blobs:
            reason = skip_reason(entry)
            if reason:
                skipped += 1
                continue
            eligible.append(entry)
        scan.files_eligible = len(eligible)
        scan.files_skipped = skipped
        db.commit()

        stored, updated, failed, skipped_extract, keep_paths = await _extract_and_store(
            db, gh, repo, scan, eligible, commit_sha
        )
        scan.files_stored = stored
        scan.files_updated = updated
        scan.files_failed = failed
        scan.files_skipped = skipped + skipped_extract

        if failed:
            scan.status = "PARTIALLY_COMPLETED"
            scan.error_message = f"{failed} file(s) could not be extracted."
            # Keep existing records: an incomplete scan must not delete files.
            scan.files_deleted = 0
        else:
            scan.files_deleted = _delete_stale_files(db, repo.id, keep_paths)
            scan.status = "COMPLETED"
            scan.error_message = None

        scan.completed_at = utcnow()
        db.commit()
        logger.info(
            "Repository scan finished",
            extra={
                "repository_id": repo.id,
                "scan_id": scan.id,
                "status": scan.status,
                "files_stored": scan.files_stored,
                "files_updated": scan.files_updated,
                "files_skipped": scan.files_skipped,
                "files_failed": scan.files_failed,
                "files_deleted": scan.files_deleted,
            },
        )
    except GitHubError as exc:
        logger.error(
            "Repository scan failed",
            extra={
                "repository_id": repo.id,
                "scan_id": scan.id,
                "github_status": exc.status,
                "error": exc.message,
            },
        )
        scan.status = "FAILED"
        scan.error_message = exc.message
        scan.completed_at = utcnow()
        scan.files_deleted = 0
        db.commit()


async def _extract_and_store(
    db: Session,
    gh,
    repo: Repository,
    scan: RepositoryScan,
    eligible: list[dict],
    commit_sha: str,
) -> tuple[int, int, int, int, set[str]]:
    sem = asyncio.Semaphore(config.SCAN_BLOB_CONCURRENCY)
    stored = updated = failed = skipped = 0
    keep_paths: set[str] = set()
    pending = 0
    limit = max_file_bytes()

    async def fetch(entry: dict):
        async with sem:
            try:
                blob = await gh.get_blob(repo.full_name, entry["sha"])
                return entry, blob, None
            except GitHubError as exc:
                return entry, None, exc

    # Process in waves so we never hold every file's content in memory.
    wave_size = max(config.SCAN_BLOB_CONCURRENCY * 4, 8)
    for i in range(0, len(eligible), wave_size):
        wave = eligible[i : i + wave_size]
        results = await asyncio.gather(*(fetch(entry) for entry in wave))
        for entry, blob, err in results:
            path = entry["path"]
            if err is not None:
                failed += 1
                keep_paths.add(path)
                logger.warning(
                    "Failed to fetch repository file",
                    extra={
                        "repository_id": repo.id,
                        "scan_id": scan.id,
                        "file_path": path,
                        "github_status": err.status,
                    },
                )
                continue
            extracted = _decode_blob(blob, path, limit)
            if extracted is None:
                skipped += 1
                logger.warning(
                    "Skipped repository file after extraction",
                    extra={
                        "repository_id": repo.id,
                        "scan_id": scan.id,
                        "file_path": path,
                    },
                )
                continue
            content, size, digest = extracted
            created = _upsert_file(db, repo.id, path, content, size, digest, commit_sha)
            keep_paths.add(path)
            if created:
                stored += 1
            else:
                updated += 1
            pending += 1
            # Drop the decoded text from this frame as soon as it is persisted.
            del content
            if pending >= config.SCAN_DB_BATCH_SIZE:
                db.commit()
                pending = 0
        if pending:
            db.commit()
            pending = 0

    return stored, updated, failed, skipped, keep_paths


def _decode_blob(blob: dict, path: str, limit: int) -> Optional[tuple[str, int, str]]:
    encoding = (blob.get("encoding") or "").lower()
    raw_content = blob.get("content")
    if raw_content is None:
        return None
    try:
        if encoding == "base64":
            data = base64.b64decode(raw_content, validate=False)
        elif encoding in ("utf-8", "utf8"):
            data = str(raw_content).encode("utf-8")
        else:
            data = base64.b64decode(raw_content, validate=False)
    except (ValueError, TypeError):
        return None

    size = len(data)
    declared = blob.get("size")
    if isinstance(declared, int):
        size = max(size, declared)
    if size > limit or len(data) > limit:
        return None
    if is_binary_bytes(data):
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    digest = hashlib.sha256(data).hexdigest()
    return text, len(data), digest


def _upsert_file(
    db: Session,
    repository_id: int,
    path: str,
    content: str,
    size: int,
    digest: str,
    commit_sha: str,
) -> bool:
    """Insert or update a file row. Returns True if a new row was created."""
    now = utcnow()
    row = (
        db.query(RepositoryFile)
        .filter(
            RepositoryFile.repository_id == repository_id,
            RepositoryFile.file_path == path,
        )
        .first()
    )
    ext = file_extension(path)
    if row is None:
        db.add(
            RepositoryFile(
                repository_id=repository_id,
                file_name=file_name(path)[:255],
                file_path=path,
                file_extension=ext,
                language=language_for(path),
                file_size=size,
                content=content,
                content_hash=digest,
                commit_sha=commit_sha,
                last_indexed_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        return True

    changed = row.content_hash != digest
    row.file_name = file_name(path)[:255]
    row.file_extension = ext
    row.language = language_for(path)
    row.file_size = size
    row.commit_sha = commit_sha
    row.last_indexed_at = now
    row.updated_at = now
    if changed:
        row.content = content
        row.content_hash = digest
    return False


def _delete_stale_files(db: Session, repository_id: int, keep_paths: set[str]) -> int:
    rows = (
        db.query(RepositoryFile)
        .filter(RepositoryFile.repository_id == repository_id)
        .all()
    )
    deleted = 0
    for row in rows:
        if row.file_path not in keep_paths:
            db.delete(row)
            deleted += 1
    return deleted
