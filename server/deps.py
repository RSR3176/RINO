from datetime import timedelta
from typing import Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import config
from database import AuthToken, SessionLocal, User, as_utc, utcnow
from security import hash_token

bearer = HTTPBearer(auto_error=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def get_current_token(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> AuthToken:
    """Resolve the Bearer token to a live AuthToken row or raise 401."""
    if creds is None or not creds.credentials:
        raise _unauthorized("Not authenticated")

    row = db.query(AuthToken).filter(AuthToken.token_hash == hash_token(creds.credentials)).first()
    if row is None:
        raise _unauthorized("Invalid token")
    if row.revoked_at is not None:
        raise _unauthorized("Token has been logged out")

    now = utcnow()
    if as_utc(row.expires_at) <= now:
        raise _unauthorized("Token expired")

    # Touch at most once a minute so reads don't turn into writes.
    if row.last_used_at is None or now - as_utc(row.last_used_at) > timedelta(minutes=1):
        row.last_used_at = now
        db.commit()
    return row


def get_current_user(token: AuthToken = Depends(get_current_token)) -> User:
    return token.user


def session_expiry(token: AuthToken):
    return as_utc(token.session_started_at) + timedelta(hours=config.SESSION_MAX_HOURS)
