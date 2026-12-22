from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import config
from database import AuthToken, User, as_utc, utcnow
from deps import get_current_token, get_db, session_expiry
from schemas import Credentials, LoginRequest, MeOut, TokenOut, UserOut, ChangePasswordIn
from security import (
    DUMMY_HASH,
    hash_password,
    hash_token,
    new_access_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(user: User) -> UserOut:
    acct = user.github_account
    return UserOut(id=user.id, username=user.username, github_login=acct.github_login if acct else None)


def _issue_token(db: Session, user: User, session_started_at=None) -> TokenOut:
    now = utcnow()
    started = session_started_at or now
    ttl = timedelta(minutes=config.TOKEN_TTL_MINUTES)
    hard_cap = as_utc(started) + timedelta(hours=config.SESSION_MAX_HOURS)
    # Never hand out a token that outlives the session cap.
    expires_at = min(now + ttl, hard_cap)

    raw = new_access_token()
    db.add(
        AuthToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            created_at=now,
            expires_at=expires_at,
            session_started_at=started,
        )
    )
    db.commit()
    return TokenOut(
        access_token=raw,
        expires_at=expires_at,
        expires_in=int((expires_at - now).total_seconds()),
        session_expires_at=hard_cap,
        user=_user_out(user),
    )


@router.post("/signup", response_model=TokenOut, status_code=201)
def signup(body: Credentials, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(username=body.username, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two signups racing for the same name
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists")
    db.refresh(user)
    return _issue_token(db, user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username.strip()).first()
    # Always run one scrypt verification so timing doesn't leak which users exist.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return _issue_token(db, user)


@router.post("/logout")
def logout(token: AuthToken = Depends(get_current_token), db: Session = Depends(get_db)):
    """Revoke the token used for this request."""
    token.revoked_at = utcnow()
    db.commit()
    return {"message": "Logged out"}


@router.post("/logout-all")
def logout_all(token: AuthToken = Depends(get_current_token), db: Session = Depends(get_db)):
    """Revoke every live token for this user (all devices)."""
    now = utcnow()
    n = (
        db.query(AuthToken)
        .filter(AuthToken.user_id == token.user_id, AuthToken.revoked_at.is_(None))
        .update({AuthToken.revoked_at: now})
    )
    db.commit()
    return {"message": "Logged out everywhere", "revoked": n}


@router.get("/me", response_model=MeOut)
def me(token: AuthToken = Depends(get_current_token)):
    return MeOut(
        user=_user_out(token.user),
        token_expires_at=as_utc(token.expires_at),
        session_expires_at=session_expiry(token),
    )


@router.post("/refresh", response_model=TokenOut)
def refresh(token: AuthToken = Depends(get_current_token), db: Session = Depends(get_db)):
    """Swap the current token for a fresh one (rotation). The old token dies.

    Refused once the session has been alive for SESSION_MAX_HOURS.
    """
    if session_expiry(token) <= utcnow():
        raise HTTPException(status_code=401, detail="Session limit reached. Please log in again.")
    token.revoked_at = utcnow()
    db.flush()
    return _issue_token(db, token.user, session_started_at=token.session_started_at)

@router.post("/change-password")
def change_password(body: ChangePasswordIn, 
                    token: AuthToken = Depends(get_current_token),
                    db: Session = Depends(get_db)):
    """Change the password for the current user."""
    user = token.user
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Invalid old password")
    if body.old_password == body.new_password:
        raise HTTPException(status_code=400, detail="New password must be different from old password")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"message": "Password changed successfully"}
