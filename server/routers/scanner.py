from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import RepositoryFile, User, as_utc
from deps import get_current_user, get_db
from routers.repos import get_owned
from scanner import ScanError, latest_scan, run_scan_job, start_scan
from schemas import RepositoryFileList, RepositoryFileOut, ScanOut, ScanStatusOut

router = APIRouter(prefix="/repos", tags=["scanner"])


def scan_out(scan) -> ScanOut:
    return ScanOut(
        id=scan.id,
        repository_id=scan.repository_id,
        status=scan.status,
        branch=scan.branch,
        commit_sha=scan.commit_sha,
        started_at=as_utc(scan.started_at),
        completed_at=as_utc(scan.completed_at),
        files_discovered=scan.files_discovered,
        files_eligible=scan.files_eligible,
        files_stored=scan.files_stored,
        files_updated=scan.files_updated,
        files_skipped=scan.files_skipped,
        files_failed=scan.files_failed,
        files_deleted=scan.files_deleted,
        error_message=scan.error_message,
        created_at=as_utc(scan.created_at),
    )


def file_out(row: RepositoryFile) -> RepositoryFileOut:
    return RepositoryFileOut(
        id=row.id,
        repository_id=row.repository_id,
        file_name=row.file_name,
        file_path=row.file_path,
        file_extension=row.file_extension,
        language=row.language,
        file_size=row.file_size,
        content_hash=row.content_hash,
        commit_sha=row.commit_sha,
        last_indexed_at=as_utc(row.last_indexed_at),
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
    )


@router.post("/{repo_id}/scan", response_model=ScanOut, status_code=202)
def scan_repository(
    repo_id: int,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Queue a scan of the repository's working branch."""
    repo = get_owned(db, user, repo_id)
    if not user.github_account:
        raise HTTPException(status_code=409, detail="GitHub is not connected")
    try:
        scan = start_scan(db, repo)
    except ScanError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    background.add_task(run_scan_job, scan.id, user.id)
    return scan_out(scan)


@router.get("/{repo_id}/scan/status", response_model=ScanStatusOut)
def scan_status(
    repo_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = get_owned(db, user, repo_id)
    scan = latest_scan(db, repo.id)
    return ScanStatusOut(
        repository_id=repo.id,
        scan=scan_out(scan) if scan else None,
    )


@router.get("/{repo_id}/files", response_model=RepositoryFileList)
def list_repository_files(
    repo_id: int,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return stored file metadata. File contents are not included."""
    repo = get_owned(db, user, repo_id)
    query = db.query(RepositoryFile).filter(RepositoryFile.repository_id == repo.id)
    total = query.count()
    rows = query.order_by(RepositoryFile.file_path).offset(offset).limit(limit).all()
    return RepositoryFileList(total=total, items=[file_out(r) for r in rows])
