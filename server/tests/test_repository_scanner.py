"""Repository scanner tests. GitHub is mocked; no real network calls."""

import hashlib

from conftest import signup
from database import RepositoryFile, SessionLocal
from scanner_filters import skip_reason


def repo_id(client, hdrs, q="alpha"):
    return client.get("/repos", params={"q": q}, headers=hdrs).json()["items"][0]["id"]


def scan_and_status(client, hdrs, rid):
    queued = client.post(f"/repos/{rid}/scan", headers=hdrs)
    status = client.get(f"/repos/{rid}/scan/status", headers=hdrs)
    return queued, status


def stored_files(repository_id):
    db = SessionLocal()
    try:
        return db.query(RepositoryFile).filter(RepositoryFile.repository_id == repository_id).all()
    finally:
        db.close()


# ---- filters -------------------------------------------------------------
def test_supported_and_ignored_paths():
    assert skip_reason({"path": "src/app.py", "type": "blob", "mode": "100644", "size": 12}) is None
    assert skip_reason({"path": "Dockerfile", "type": "blob", "mode": "100644", "size": 12}) is None
    assert skip_reason({"path": "README.md", "type": "blob", "mode": "100644", "size": 12}) is None
    assert skip_reason({"path": "image.png", "type": "blob", "mode": "100644", "size": 12}) == "unsupported_extension"
    assert skip_reason({"path": "node_modules/pkg/index.js", "type": "blob", "mode": "100644", "size": 12}) == "ignored_directory"
    assert skip_reason({"path": "src/link.py", "type": "blob", "mode": "120000", "size": 12}) == "symlink"
    assert skip_reason({"path": "vendor/lib", "type": "tree", "mode": "040000"}) == "not_a_file"
    assert skip_reason({"path": "app.min.js", "type": "blob", "mode": "100644", "size": 12}) == "generated"
    assert skip_reason(
        {"path": "big.py", "type": "blob", "mode": "100644", "size": 50},
        max_bytes=10,
    ) == "oversized"


# ---- auth / ownership ----------------------------------------------------
def test_scan_requires_auth(client, linked):
    rid = repo_id(client, linked)
    assert client.post(f"/repos/{rid}/scan").status_code == 401
    assert client.get(f"/repos/{rid}/scan/status").status_code == 401
    assert client.get(f"/repos/{rid}/files").status_code == 401


def test_scan_requires_github_connection(client, auth):
    from database import Repository, SessionLocal, User

    db = SessionLocal()
    try:
        user = db.query(User).one()
        row = Repository(
            user_id=user.id,
            name="alpha",
            full_name="octo/alpha",
            url="https://github.com/octo/alpha",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        rid = row.id
    finally:
        db.close()
    assert client.post(f"/repos/{rid}/scan", headers=auth).status_code == 409


def test_scan_hides_other_users_repos(client, linked, gh):
    gh.add_file("octo/alpha", "main.py", "print('hi')\n")
    rid = repo_id(client, linked)
    other = {"Authorization": f"Bearer {signup(client, 'mallory', 'mallory-pass1')['access_token']}"}
    assert client.post(f"/repos/{rid}/scan", headers=other).status_code == 404
    assert client.get(f"/repos/{rid}/scan/status", headers=other).status_code == 404
    assert client.get(f"/repos/{rid}/files", headers=other).status_code == 404


def test_invalid_repository_id(client, linked):
    assert client.post("/repos/9999/scan", headers=linked).status_code == 404
    assert client.get("/repos/9999/scan/status", headers=linked).status_code == 404
    assert client.get("/repos/9999/files", headers=linked).status_code == 404


# ---- successful scan -----------------------------------------------------
def test_successful_scan_filters_and_extracts(client, linked, gh):
    gh.add_file("octo/alpha", "src/app.py", "print('hello')\n")
    gh.add_file("octo/alpha", "src/util.ts", "export const n = 1;\n")
    gh.add_file("octo/alpha", "README.md", "# Alpha\n")
    gh.add_file("octo/alpha", "Dockerfile", "FROM python:3.12\n")
    gh.add_file("octo/alpha", "node_modules/leftpad/index.js", "module.exports = 1;\n")
    gh.add_file("octo/alpha", "assets/logo.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    gh.add_file("octo/alpha", "notes.txt", "not a supported extension\n")
    gh.add_file("octo/alpha", "pkg/__pycache__/app.cpython-315.pyc", b"\x00\x01binary")
    gh.add_file("octo/alpha", "src/link.py", "src/app.py", mode="120000")
    gh.add_file("octo/alpha", "nested/dir/mod.py", "VALUE = 2\n")

    rid = repo_id(client, linked)
    queued, status = scan_and_status(client, linked, rid)
    assert queued.status_code == 202
    assert queued.json()["status"] == "PENDING"
    body = status.json()["scan"]
    assert body["status"] == "COMPLETED"
    assert body["commit_sha"]
    assert body["files_stored"] == 5
    assert body["files_failed"] == 0

    files = client.get(f"/repos/{rid}/files", headers=linked).json()
    paths = sorted(item["file_path"] for item in files["items"])
    assert paths == ["Dockerfile", "README.md", "nested/dir/mod.py", "src/app.py", "src/util.ts"]
    assert all("content" not in item for item in files["items"])
    assert files["items"][0]["last_indexed_at"].endswith(("Z", "+00:00"))

    rows = {row.file_path: row for row in stored_files(rid)}
    assert rows["src/app.py"].content == "print('hello')\n"
    assert rows["src/app.py"].content_hash == hashlib.sha256(b"print('hello')\n").hexdigest()
    assert rows["src/app.py"].language == "Python"
    assert rows["Dockerfile"].file_extension == ".dockerfile"


def test_oversized_and_binary_files_are_skipped(client, linked, gh, monkeypatch):
    monkeypatch.setattr("scanner_filters.config.SCAN_MAX_FILE_BYTES", 20)
    monkeypatch.setattr("scanner.config.SCAN_MAX_FILE_BYTES", 20)
    gh.add_file("octo/alpha", "small.py", "x = 1\n")
    gh.add_file("octo/alpha", "huge.py", "a" * 50)
    gh.add_file("octo/alpha", "blob.py", b"abc\x00def")

    rid = repo_id(client, linked)
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "COMPLETED"
    paths = [item["file_path"] for item in client.get(f"/repos/{rid}/files", headers=linked).json()["items"]]
    assert paths == ["small.py"]
    assert body["files_skipped"] >= 2


def test_rescan_does_not_duplicate_and_updates_changed_files(client, linked, gh):
    gh.add_file("octo/alpha", "app.py", "print(1)\n")
    gh.add_file("octo/alpha", "keep.py", "KEEP = True\n")
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)
    first = stored_files(rid)
    assert len(first) == 2
    first_ids = {row.file_path: row.id for row in first}

    gh.add_file("octo/alpha", "app.py", "print(2)\n")
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "COMPLETED"
    rows = stored_files(rid)
    assert len(rows) == 2
    by_path = {row.file_path: row for row in rows}
    assert by_path["app.py"].id == first_ids["app.py"]
    assert by_path["app.py"].content == "print(2)\n"
    assert by_path["keep.py"].id == first_ids["keep.py"]
    assert body["files_updated"] == 2
    assert body["files_stored"] == 0


def test_deleted_files_removed_only_after_complete_scan(client, linked, gh):
    gh.add_file("octo/alpha", "app.py", "print(1)\n")
    gh.add_file("octo/alpha", "old.py", "OLD = 1\n")
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)
    assert len(stored_files(rid)) == 2

    gh.remove_file("octo/alpha", "old.py")
    _, status = scan_and_status(client, linked, rid)
    assert status.json()["scan"]["status"] == "COMPLETED"
    assert status.json()["scan"]["files_deleted"] == 1
    paths = [row.file_path for row in stored_files(rid)]
    assert paths == ["app.py"]


def test_truncated_tree_is_walked(client, linked, gh):
    gh.truncate_tree = True
    gh.add_file("octo/alpha", "src/app.py", "print('tree')\n")
    gh.add_file("octo/alpha", "src/lib/util.py", "N = 1\n")
    rid = repo_id(client, linked)
    _, status = scan_and_status(client, linked, rid)
    assert status.json()["scan"]["status"] == "COMPLETED"
    paths = sorted(row.file_path for row in stored_files(rid))
    assert paths == ["src/app.py", "src/lib/util.py"]


# ---- failures ------------------------------------------------------------
def test_missing_branch_marks_scan_failed(client, linked, gh):
    rid = repo_id(client, linked, "empty")
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "FAILED"
    assert "not found" in body["error_message"].lower()
    assert stored_files(rid) == []


def test_rate_limit_fails_scan_without_deleting_files(client, linked, gh):
    gh.add_file("octo/alpha", "app.py", "print(1)\n")
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)
    assert len(stored_files(rid)) == 1

    gh.rate_limited = True
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "FAILED"
    assert "rate limit" in body["error_message"].lower()
    assert len(stored_files(rid)) == 1


def test_network_failure_does_not_delete_files(client, linked, gh):
    gh.add_file("octo/alpha", "app.py", "print(1)\n")
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)

    gh.network_error = True
    _, status = scan_and_status(client, linked, rid)
    assert status.json()["scan"]["status"] == "FAILED"
    assert len(stored_files(rid)) == 1


def test_partial_blob_failure_keeps_existing_records(client, linked, gh):
    sha_keep = gh.add_file("octo/alpha", "keep.py", "KEEP = 1\n")
    sha_gone = gh.add_file("octo/alpha", "flaky.py", "FLAKY = 1\n")
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)
    assert len(stored_files(rid)) == 2

    gh.missing_blobs.add(sha_gone)
    gh.remove_file("octo/alpha", "keep.py")
    # keep.py is gone from the tree, flaky.py cannot be fetched.
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "PARTIALLY_COMPLETED"
    assert body["files_failed"] == 1
    assert body["files_deleted"] == 0
    paths = sorted(row.file_path for row in stored_files(rid))
    # Incomplete scan must not delete keep.py even though it disappeared from the tree.
    assert paths == ["flaky.py", "keep.py"]
    assert sha_keep  # used to document the original blob


def test_expired_github_token_fails_scan(client, linked, gh):
    gh.add_file("octo/alpha", "app.py", "print(1)\n")
    rid = repo_id(client, linked)
    gh.tokens.clear()
    _, status = scan_and_status(client, linked, rid)
    assert status.json()["scan"]["status"] == "FAILED"
    assert stored_files(rid) == []


def test_scan_status_before_any_scan(client, linked):
    rid = repo_id(client, linked)
    r = client.get(f"/repos/{rid}/scan/status", headers=linked)
    assert r.status_code == 200
    assert r.json() == {"repository_id": rid, "scan": None}


def test_invalid_encodings_do_not_crash_scan(client, linked, gh):
    gh.add_file("octo/alpha", "ok.py", "print('ok')\n")
    gh.add_file("octo/alpha", "bad.py", b"\xff\xfe\xfd")
    rid = repo_id(client, linked)
    _, status = scan_and_status(client, linked, rid)
    body = status.json()["scan"]
    assert body["status"] == "COMPLETED"
    paths = [row.file_path for row in stored_files(rid)]
    assert paths == ["ok.py"]


def test_scan_logs_do_not_include_file_contents_or_tokens(client, linked, gh, tmp_path, monkeypatch):
    from logging_config import configure_logging, reset_logging_state

    monkeypatch.setenv("LOG_DIRECTORY", str(tmp_path))
    reset_logging_state()
    configure_logging(force=True)

    secret_source = "API_TOKEN = 'ghp_should_never_be_logged'\n"
    gh.add_file("octo/alpha", "secret.py", secret_source)
    rid = repo_id(client, linked)
    scan_and_status(client, linked, rid)

    log_file = tmp_path / "rino.log"
    raw = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
    reset_logging_state()
    configure_logging(force=True)
    assert "ghp_should_never_be_logged" not in raw
    assert "good-token" not in raw
    assert secret_source not in raw
