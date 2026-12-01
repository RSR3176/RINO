from datetime import timedelta

from conftest import signup
from database import AuthToken, SessionLocal, User, utcnow


def hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_signup_login_me(client):
    s = signup(client)
    assert s["token_type"] == "bearer" and s["expires_in"] == 3600
    assert s["access_token"].startswith("rino_")

    r = client.post("/auth/login", json={"username": "soumya", "password": "correct-horse"})
    assert r.status_code == 200
    tok = r.json()["access_token"]
    me = client.get("/auth/me", headers=hdr(tok)).json()
    assert me["user"]["username"] == "soumya"


def test_password_is_hashed_and_token_stored_hashed(client):
    s = signup(client)
    db = SessionLocal()
    try:
        u = db.query(User).one()
        assert "correct-horse" not in u.password_hash and u.password_hash.startswith("scrypt$")
        assert db.query(AuthToken).one().token_hash != s["access_token"]
    finally:
        db.close()


def test_bad_credentials_same_error(client):
    signup(client)
    wrong_pw = client.post("/auth/login", json={"username": "soumya", "password": "nope-nope-1"})
    no_user = client.post("/auth/login", json={"username": "ghost", "password": "nope-nope-1"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


def test_signup_validation_and_duplicate(client):
    assert client.post("/auth/signup", json={"username": "ab", "password": "longenough1"}).status_code == 422
    assert client.post("/auth/signup", json={"username": "okname", "password": "short"}).status_code == 422
    signup(client)
    dup = client.post("/auth/signup", json={"username": "soumya", "password": "correct-horse"})
    assert dup.status_code == 409


def test_missing_and_garbage_token(client):
    assert client.get("/repos").status_code == 401
    assert client.get("/repos", headers=hdr("rino_garbage")).status_code == 401


def test_logout_revokes_token(client):
    tok = signup(client)["access_token"]
    assert client.post("/auth/logout", headers=hdr(tok)).status_code == 200
    r = client.get("/auth/me", headers=hdr(tok))
    assert r.status_code == 401 and "logged out" in r.json()["detail"]
    # logging out twice is a 401, not a crash
    assert client.post("/auth/logout", headers=hdr(tok)).status_code == 401


def test_logout_only_kills_that_token(client):
    t1 = signup(client)["access_token"]
    t2 = client.post("/auth/login", json={"username": "soumya", "password": "correct-horse"}).json()["access_token"]
    client.post("/auth/logout", headers=hdr(t1))
    assert client.get("/auth/me", headers=hdr(t2)).status_code == 200


def test_logout_all(client):
    t1 = signup(client)["access_token"]
    t2 = client.post("/auth/login", json={"username": "soumya", "password": "correct-horse"}).json()["access_token"]
    assert client.post("/auth/logout-all", headers=hdr(t1)).json()["revoked"] == 2
    assert client.get("/auth/me", headers=hdr(t2)).status_code == 401


def _age(tok_row_id, minutes=0, started_hours=None):
    db = SessionLocal()
    try:
        row = db.query(AuthToken).filter(AuthToken.id == tok_row_id).one()
        if minutes:
            row.expires_at = utcnow() - timedelta(minutes=minutes)
        if started_hours is not None:
            row.session_started_at = utcnow() - timedelta(hours=started_hours)
        db.commit()
    finally:
        db.close()


def test_expired_token_rejected(client):
    tok = signup(client)["access_token"]
    _age(1, minutes=1)
    r = client.get("/auth/me", headers=hdr(tok))
    assert r.status_code == 401 and r.json()["detail"] == "Token expired"


def test_refresh_rotates_token(client):
    old = signup(client)["access_token"]
    r = client.post("/auth/refresh", headers=hdr(old))
    assert r.status_code == 200
    new = r.json()["access_token"]
    assert new != old
    assert client.get("/auth/me", headers=hdr(old)).status_code == 401
    assert client.get("/auth/me", headers=hdr(new)).status_code == 200


def test_refresh_blocked_after_session_cap(client):
    tok = signup(client)["access_token"]
    _age(1, started_hours=9)
    assert client.post("/auth/refresh", headers=hdr(tok)).status_code == 401


def test_refreshed_token_never_outlives_session_cap(client):
    tok = signup(client)["access_token"]
    _age(1, started_hours=7.5)  # 30 min of session left
    r = client.post("/auth/refresh", headers=hdr(tok)).json()
    assert r["expires_in"] <= 31 * 60
