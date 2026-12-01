from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import GitHubAccount, Repository, User, as_utc, utcnow
from deps import get_current_user, get_db
from github_client import GitHubClient, GitHubError, normalize_repo, parse_repo_ref
from schemas import GitHubAccountOut, GitHubConnectIn, SyncOut
from security import decrypt_secret, encrypt_secret

router = APIRouter(prefix="/github", tags=["github"])


def gh_error(exc: GitHubError) -> HTTPException:
    # 401 from GitHub must not look like a Rino session expiry to the client.
    status = 400 if exc.status == 401 else exc.status
    return HTTPException(status_code=status, detail=exc.message)


def client_for(user: User) -> GitHubClient:
    acct = user.github_account
    token = decrypt_secret(acct.token_encrypted) if acct and acct.token_encrypted else None
    return GitHubClient(token)


def _account_out(acct: GitHubAccount | None) -> GitHubAccountOut:
    if not acct:
        return GitHubAccountOut(connected=False)
    return GitHubAccountOut(
        connected=True,
        github_login=acct.github_login,
        has_token=bool(acct.token_encrypted),
        connected_at=as_utc(acct.connected_at),
        last_synced_at=as_utc(acct.last_synced_at),
    )


async def sync_repos(db: Session, user: User) -> SyncOut:
    acct = user.github_account
    gh = client_for(user)
    try:
        raw = await gh.list_repos(acct.github_login)
    except GitHubError as exc:
        raise gh_error(exc)

    remote = {r["full_name"]: normalize_repo(r) for r in raw}
    existing = {
        r.full_name: r for r in db.query(Repository).filter(Repository.user_id == user.id).all()
    }

    added = updated = removed = 0
    for full_name, data in remote.items():
        row = existing.get(full_name)
        if row is None:
            db.add(Repository(user_id=user.id, branch=data["default_branch"], source="sync", **data))
            added += 1
        else:
            # Refresh GitHub-owned fields only; keep the user's own edits
            # (branch, status, description override stays if they set one).
            for key in ("github_id", "name", "url", "default_branch", "language",
                        "is_private", "is_archived"):
                setattr(row, key, data[key])
            if row.source == "sync":
                row.description = data["description"]
            updated += 1

    # Synced repos that vanished from GitHub (deleted / access lost). Manual ones stay.
    for full_name, row in existing.items():
        if row.source == "sync" and full_name not in remote:
            db.delete(row)
            removed += 1

    acct.last_synced_at = utcnow()
    db.commit()
    return SyncOut(
        message=f"Synced {len(remote)} repositories from GitHub",
        added=added, updated=updated, removed=removed, total=len(remote),
    )


@router.get("/account", response_model=GitHubAccountOut)
def get_account(user: User = Depends(get_current_user)):
    return _account_out(user.github_account)


@router.post("/connect", response_model=SyncOut)
async def connect(
    body: GitHubConnectIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Link a GitHub account, then import its repos.

    - With a token: verified against GitHub, private repos are included.
    - Without a token: `github_username` is required, public repos only.
    """
    username = (body.github_username or "").strip() or None
    token = (body.github_token or "").strip() or None
    if not token and not username:
        raise HTTPException(status_code=422, detail="Provide a GitHub username, a token, or both")

    github_user_id = None
    if token:
        try:
            me = await GitHubClient(token).get_authenticated_user()
        except GitHubError as exc:
            raise gh_error(exc)
        login = me["login"]
        github_user_id = me.get("id")
        if username and username.lower() != login.lower():
            raise HTTPException(
                status_code=400,
                detail=f"Token belongs to '{login}', not '{username}'",
            )
    else:
        login = username

    acct = user.github_account
    was_new = acct is None
    if was_new:
        acct = GitHubAccount(user_id=user.id, github_login=login)
        db.add(acct)
    acct.github_login = login
    acct.github_user_id = github_user_id
    acct.token_encrypted = encrypt_secret(token) if token else None
    acct.connected_at = utcnow()
    db.commit()
    db.refresh(user)

    try:
        return await sync_repos(db, user)
    except HTTPException:
        # Don't leave a half-linked account behind if the first import failed.
        if was_new:
            db.delete(user.github_account)
            db.commit()
        raise


@router.post("/sync", response_model=SyncOut)
async def sync(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.github_account:
        raise HTTPException(status_code=409, detail="GitHub is not connected")
    return await sync_repos(db, user)


@router.delete("/disconnect")
def disconnect(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Unlink GitHub and forget the stored token. Synced repos are removed from
    Rino; repos added manually are kept. Nothing is changed on GitHub."""
    if not user.github_account:
        raise HTTPException(status_code=409, detail="GitHub is not connected")
    removed = (
        db.query(Repository)
        .filter(Repository.user_id == user.id, Repository.source == "sync")
        .delete()
    )
    db.delete(user.github_account)
    db.commit()
    return {"message": "GitHub disconnected", "repos_removed": removed}


@router.get("/lookup")
async def lookup(
    repo: str = Query(description="'owner/name' or a github.com URL"),
    user: User = Depends(get_current_user),
):
    """Preview a repo straight from GitHub without saving it."""
    try:
        full_name = parse_repo_ref(repo)
        data = await client_for(user).get_repo(full_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except GitHubError as exc:
        raise gh_error(exc)
    return normalize_repo(data)
