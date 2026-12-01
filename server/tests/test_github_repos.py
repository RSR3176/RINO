from conftest import signup


def names(resp):
    return sorted(r["full_name"] for r in resp.json()["items"])


# ---- connect / sync ------------------------------------------------------
def test_connect_with_token_syncs_repos_and_encrypts_token(client, auth):
    r = client.post("/github/connect", json={"github_token": "good-token"}, headers=auth)
    assert r.status_code == 200 and r.json()["total"] == 3 and r.json()["added"] == 3

    acct = client.get("/github/account", headers=auth).json()
    assert acct == {**acct, "connected": True, "github_login": "octo", "has_token": True}
    assert acct["last_synced_at"].endswith(("Z", "+00:00"))

    from database import GitHubAccount, SessionLocal
    db = SessionLocal()
    try:
        stored = db.query(GitHubAccount).one().token_encrypted
        assert stored and "good-token" not in stored
    finally:
        db.close()


def test_connect_bad_token_rejected_and_nothing_saved(client, auth):
    r = client.post("/github/connect", json={"github_token": "bogus"}, headers=auth)
    assert r.status_code == 400  # not 401: must not look like a Rino logout
    assert client.get("/github/account", headers=auth).json()["connected"] is False


def test_connect_token_username_mismatch(client, auth):
    r = client.post("/github/connect", json={"github_token": "good-token", "github_username": "someone"}, headers=auth)
    assert r.status_code == 400 and "octo" in r.json()["detail"]


def test_connect_public_username_only(client, auth):
    r = client.post("/github/connect", json={"github_username": "octo"}, headers=auth)
    assert r.status_code == 200 and r.json()["total"] == 3
    assert client.get("/github/account", headers=auth).json()["has_token"] is False


def test_connect_unknown_user_leaves_no_account(client, auth):
    r = client.post("/github/connect", json={"github_username": "nobody-here"}, headers=auth)
    assert r.status_code == 404
    assert client.get("/github/account", headers=auth).json()["connected"] is False


def test_connect_needs_something(client, auth):
    assert client.post("/github/connect", json={}, headers=auth).status_code == 422


def test_sync_adds_updates_removes_and_keeps_user_edits(client, linked, gh):
    rid = client.get("/repos", headers=linked).json()["items"][0]["id"]
    client.patch(f"/repos/{rid}", json={"branch": "develop", "status": "Paused"}, headers=linked)

    del gh.repos["octo/beta"]
    gh.add_repo("octo/gamma")
    r = client.post("/github/sync", headers=linked).json()
    assert (r["added"], r["removed"], r["total"]) == (1, 1, 3)
    assert names(client.get("/repos", headers=linked)) == ["octo/alpha", "octo/empty", "octo/gamma"]

    kept = client.get(f"/repos/{rid}", headers=linked).json()
    assert kept["branch"] == "develop" and kept["status"] == "Paused"


def test_disconnect_removes_synced_keeps_manual(client, linked, gh):
    gh.add_repo("other/lib")
    assert client.post("/repos", json={"repo": "other/lib"}, headers=linked).status_code == 201
    r = client.delete("/github/disconnect", headers=linked).json()
    assert r["repos_removed"] == 3
    assert names(client.get("/repos", headers=linked)) == ["other/lib"]
    assert client.get("/github/account", headers=linked).json()["connected"] is False


def test_sync_requires_connection(client, auth):
    assert client.post("/github/sync", headers=auth).status_code == 409


def test_lookup(client, linked):
    r = client.get("/github/lookup", params={"repo": "https://github.com/octo/alpha.git"}, headers=linked)
    assert r.status_code == 200 and r.json()["full_name"] == "octo/alpha"
    assert client.get("/github/lookup", params={"repo": "octo/missing"}, headers=linked).status_code == 404
    assert client.get("/github/lookup", params={"repo": "not a repo"}, headers=linked).status_code == 422


# ---- CRUD ---------------------------------------------------------------
def test_list_search_and_filter(client, linked):
    assert client.get("/repos", headers=linked).json()["total"] == 3
    assert names(client.get("/repos", params={"q": "alp"}, headers=linked)) == ["octo/alpha"]
    assert client.get("/repos", params={"readiness": "ready"}, headers=linked).json()["total"] == 0
    assert client.get("/repos", params={"readiness": "bad"}, headers=linked).status_code == 422


def test_create_duplicate_and_not_found(client, linked, gh):
    gh.add_repo("other/lib")
    r = client.post("/repos", json={"repo": "https://github.com/other/lib"}, headers=linked)
    assert r.status_code == 201 and r.json()["source"] == "manual"
    assert client.post("/repos", json={"repo": "other/lib"}, headers=linked).status_code == 409
    assert client.post("/repos", json={"repo": "OTHER/LIB"}, headers=linked).status_code == 409
    assert client.post("/repos", json={"repo": "other/ghost"}, headers=linked).status_code == 404
    assert client.post("/repos", json={"repo": "///"}, headers=linked).status_code == 422


def test_read_update_delete(client, linked):
    rid = client.get("/repos", params={"q": "beta"}, headers=linked).json()["items"][0]["id"]
    assert client.get(f"/repos/{rid}", headers=linked).json()["full_name"] == "octo/beta"

    up = client.patch(f"/repos/{rid}", json={"description": "my note", "branch": "dev"}, headers=linked)
    assert up.status_code == 200 and up.json()["description"] == "my note" and up.json()["branch"] == "dev"
    assert client.patch(f"/repos/{rid}", json={}, headers=linked).status_code == 422
    assert client.patch(f"/repos/{rid}", json={"status": "Weird"}, headers=linked).status_code == 422

    assert client.delete(f"/repos/{rid}", headers=linked).status_code == 204
    assert client.get(f"/repos/{rid}", headers=linked).status_code == 404
    assert client.delete(f"/repos/{rid}", headers=linked).status_code == 404


def test_users_cannot_touch_each_others_repos(client, linked):
    rid = client.get("/repos", headers=linked).json()["items"][0]["id"]
    other = {"Authorization": f"Bearer {signup(client, 'mallory', 'mallory-pass1')['access_token']}"}
    assert client.get("/repos", headers=other).json()["total"] == 0
    assert client.get(f"/repos/{rid}", headers=other).status_code == 404
    assert client.patch(f"/repos/{rid}", json={"branch": "x"}, headers=other).status_code == 404
    assert client.delete(f"/repos/{rid}", headers=other).status_code == 404
    assert client.post(f"/repos/{rid}/readiness/check", headers=other).status_code == 404


# ---- readiness ----------------------------------------------------------
def by_name(repo):
    return {c["name"]: c for c in repo["readiness"]["checks"]}


def repo_id(client, hdrs, q):
    return client.get("/repos", params={"q": q}, headers=hdrs).json()["items"][0]["id"]


def test_unchecked_by_default(client, linked):
    rid = repo_id(client, linked, "alpha")
    r = client.get(f"/repos/{rid}/readiness", headers=linked).json()
    assert r["state"] == "unknown" and r["checks"] == [] and r["checked_at"] is None


def test_ready_repo(client, linked):
    rid = repo_id(client, linked, "alpha")
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked).json()
    assert r["readiness"]["state"] == "ready" and r["readiness"]["checked_at"]
    # timestamps must carry a timezone or browsers read them as local time
    assert r["readiness"]["checked_at"].endswith(("Z", "+00:00"))
    assert r["created_at"].endswith(("Z", "+00:00"))
    assert all(c["passed"] for c in r["readiness"]["checks"])
    # result is persisted
    assert client.get(f"/repos/{rid}/readiness", headers=linked).json()["state"] == "ready"


def test_advisory_failures_do_not_block(client, linked):
    rid = repo_id(client, linked, "beta")  # no readme, no push
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked).json()
    c = by_name(r)
    assert r["readiness"]["state"] == "ready"
    assert not c["has_readme"]["passed"] and not c["write_access"]["passed"]
    assert not c["has_readme"]["required"]


def test_empty_repo_not_ready(client, linked):
    rid = repo_id(client, linked, "empty")
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked).json()
    assert r["readiness"]["state"] == "not_ready"
    assert not by_name(r)["default_branch_exists"]["passed"]


def test_archived_repo_not_ready_and_flag_refreshed(client, linked, gh):
    rid = repo_id(client, linked, "alpha")
    gh.repos["octo/alpha"]["archived"] = True
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked).json()
    assert r["readiness"]["state"] == "not_ready" and r["is_archived"] is True


def test_deleted_on_github_not_ready(client, linked, gh):
    rid = repo_id(client, linked, "alpha")
    del gh.repos["octo/alpha"]
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked).json()
    assert r["readiness"]["state"] == "not_ready"
    assert by_name(r)["accessible"]["passed"] is False


def test_rate_limit_is_an_error_not_a_verdict(client, linked, gh):
    rid = repo_id(client, linked, "alpha")
    client.post(f"/repos/{rid}/readiness/check", headers=linked)  # ready
    gh.rate_limited = True
    r = client.post(f"/repos/{rid}/readiness/check", headers=linked)
    assert r.status_code == 429
    gh.rate_limited = False
    assert client.get(f"/repos/{rid}/readiness", headers=linked).json()["state"] == "ready"


def test_check_all(client, linked):
    r = client.post("/repos/readiness/check-all", headers=linked).json()
    assert r["checked"] == 3 and r["failed"] == 0
    states = {x["full_name"]: x["readiness"]["state"] for x in client.get("/repos", headers=linked).json()["items"]}
    assert states == {"octo/alpha": "ready", "octo/beta": "ready", "octo/empty": "not_ready"}
    # only_unchecked skips what is already checked
    assert client.post("/repos/readiness/check-all", headers=linked).json()["checked"] == 0
    assert client.post("/repos/readiness/check-all", params={"only_unchecked": "false"}, headers=linked).json()["checked"] == 3
