import asyncio
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import Repository, User, as_utc
from deps import get_current_user, get_db
from github_client import GitHubError, normalize_repo, parse_repo_ref
from routers.github import client_for, gh_error
from schemas import ReadinessOut, RepoCreate, RepoList, RepoOut, RepoUpdate

router = APIRouter(prefix="/repos", tags=["repos"])

CHECK_ALL_LIMIT = 50
CHECK_CONCURRENCY = 5


def repo_out(r: Repository) -> RepoOut:
    return RepoOut(
        id=r.id, name=r.name, full_name=r.full_name, url=r.url,
        description=r.description, language=r.language,
        is_private=r.is_private, is_archived=r.is_archived,
        default_branch=r.default_branch, branch=r.branch,
        status=r.status, source=r.source,
        readiness=ReadinessOut(
            state=r.readiness_state, checked_at=as_utc(r.readiness_checked_at),
            checks=r.readiness_report or [],
        ),
        created_at=as_utc(r.created_at), updated_at=as_utc(r.updated_at),
    )


def get_owned(db: Session, user: User, repo_id: int) -> Repository:
    row = db.query(Repository).filter(Repository.id == repo_id, Repository.user_id == user.id).first()
    if row is None:  # same answer for "missing" and "someone else's"
        raise HTTPException(status_code=404, detail="Repository not found")
    return row


def apply_check(row: Repository, result: dict) -> None:
    row.readiness_state = result["state"]
    row.readiness_report = result["checks"]
    row.readiness_checked_at = result["checked_at"]
    fresh = result.get("repo")
    if fresh:  # GitHub is the source of truth for these
        row.is_archived = fresh["is_archived"]
        row.is_private = fresh["is_private"]
        row.default_branch = fresh["default_branch"]


# ---- Read (list) ------------------------------------------------------
@router.get("", response_model=RepoList)
def list_repos(
    q: Optional[str] = Query(default=None, description="match name / description"),
    readiness: Optional[Literal["unknown", "ready", "not_ready"]] = None,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Repository).filter(Repository.user_id == user.id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Repository.full_name.ilike(like), Repository.description.ilike(like)))
    if readiness:
        query = query.filter(Repository.readiness_state == readiness)
    total = query.count()
    rows = query.order_by(Repository.full_name).offset(offset).limit(limit).all()
    return RepoList(total=total, items=[repo_out(r) for r in rows])


# ---- Create -----------------------------------------------------------
@router.post("", response_model=RepoOut, status_code=201)
async def add_repo(
    body: RepoCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        full_name = parse_repo_ref(body.repo)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    dup = db.query(Repository).filter(
        Repository.user_id == user.id, Repository.full_name.ilike(full_name)
    ).first()
    if dup:
        raise HTTPException(status_code=409, detail=f"{dup.full_name} is already added")

    try:
        data = normalize_repo(await client_for(user).get_repo(full_name))
    except GitHubError as exc:
        raise gh_error(exc)

    row = Repository(user_id=user.id, branch=data["default_branch"], source="manual", **data)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"{data['full_name']} is already added")
    db.refresh(row)
    return repo_out(row)


# ---- Batch readiness (declared before /{repo_id}) ------------------------
@router.post("/readiness/check-all")
async def check_all(
    only_unchecked: bool = True,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Repository).filter(Repository.user_id == user.id)
    if only_unchecked:
        query = query.filter(Repository.readiness_state == "unknown")
    rows = query.order_by(Repository.full_name).limit(CHECK_ALL_LIMIT).all()

    gh = client_for(user)
    sem = asyncio.Semaphore(CHECK_CONCURRENCY)

    async def one(row: Repository):
        async with sem:
            try:
                return row, await gh.check_readiness(row.full_name), None
            except GitHubError as exc:
                return row, None, exc

    results = await asyncio.gather(*(one(r) for r in rows))
    checked = failed = 0
    last_error = None
    for row, result, err in results:  # DB writes stay on one thread
        if err:
            failed += 1
            last_error = err.message
        else:
            apply_check(row, result)
            checked += 1
    db.commit()
    return {"checked": checked, "failed": failed, "error": last_error,
            "capped_at": CHECK_ALL_LIMIT}


# ---- Read (one) -------------------------------------------------------
@router.get("/{repo_id}", response_model=RepoOut)
def get_repo(repo_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return repo_out(get_owned(db, user, repo_id))


# ---- Update -----------------------------------------------------------
@router.patch("/{repo_id}", response_model=RepoOut)
def update_repo(
    repo_id: int,
    body: RepoUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = get_owned(db, user, repo_id)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Nothing to update")
    for key, value in changes.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return repo_out(row)


# ---- Delete -----------------------------------------------------------
@router.delete("/{repo_id}", status_code=204)
def delete_repo(repo_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Remove the repo from Rino. The GitHub repository itself is never touched."""
    db.delete(get_owned(db, user, repo_id))
    db.commit()
    return Response(status_code=204)


# ---- Readiness --------------------------------------------------------
@router.get("/{repo_id}/readiness", response_model=ReadinessOut)
def get_readiness(repo_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Last stored result (no GitHub call)."""
    return repo_out(get_owned(db, user, repo_id)).readiness


@router.post("/{repo_id}/readiness/check", response_model=RepoOut)
async def check_readiness(
    repo_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ask GitHub now, store the result, and return the updated repo."""
    row = get_owned(db, user, repo_id)
    try:
        result = await client_for(user).check_readiness(row.full_name)
    except GitHubError as exc:
        raise gh_error(exc)
    apply_check(row, result)
    db.commit()
    db.refresh(row)
    return repo_out(row)
