# Rino: database schema and API reference

Interactive docs while the server runs: `http://localhost:8000/docs`.

## 1. Database schema

Source of truth is `server/database.py`. The Postgres DDL is in `server/schema.sql`.

```
users 1──* auth_tokens
users 1──1 github_accounts
users 1──* repositories        UNIQUE (user_id, full_name)
repositories 1──* repository_files   UNIQUE (repository_id, file_path)
repositories 1──* repository_scans
```

### users
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| username | varchar(64) | unique, indexed |
| password_hash | varchar(255) | `scrypt$n$r$p$salt$hash` |
| created_at | timestamptz | |

### auth_tokens: one row per issued token
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK users, cascade | indexed |
| token_hash | varchar(64) | SHA-256 of the token, unique. The raw token is never stored. |
| created_at / expires_at | timestamptz | `expires_at` = created + 60 min (capped by session limit) |
| session_started_at | timestamptz | original login time, copied on refresh. Drives the 8 h cap. |
| last_used_at | timestamptz | updated at most once a minute |
| revoked_at | timestamptz null | set by logout / refresh / logout-all |

### github_accounts: at most one per user
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK users, cascade, unique | |
| github_login | varchar(64) | |
| github_user_id | bigint null | |
| token_encrypted | text null | Fernet ciphertext. NULL means public repos only. |
| connected_at, last_synced_at | timestamptz | |

### repositories
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| user_id | FK users, cascade | indexed |
| github_id | bigint null | |
| name, full_name, url | varchar | `full_name` = `owner/name` |
| default_branch | varchar | GitHub's default, refreshed on sync/check |
| description, language | text / varchar null | |
| is_private, is_archived | boolean | |
| **branch** | varchar | the branch Rino works on (editable, defaults to `default_branch`) |
| **status** | varchar | `Connected` or `Paused` (editable) |
| source | varchar | `sync` (imported) or `manual` (added by name) |
| readiness_state | varchar | `unknown`, `ready`, `not_ready` |
| readiness_report | json null | list of checks from the last run |
| readiness_checked_at | timestamptz null | |
| created_at, updated_at | timestamptz | |

### repository_files: scanned source files
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| repository_id | FK repositories, cascade | indexed |
| file_name, file_path | varchar / text | path is repository-relative; unique with repository_id |
| file_extension, language | varchar null | |
| file_size | bigint null | |
| content | text null | decoded UTF-8 source. Not returned by the list API. |
| content_hash | varchar(64) null | SHA-256 of the raw bytes |
| commit_sha | varchar(64) null | commit scanned |
| last_indexed_at | timestamptz null | last successful store/update |
| created_at, updated_at | timestamptz | |

### repository_scans: one row per scan run
| Column | Type | Notes |
|---|---|---|
| id | serial PK | |
| repository_id | FK repositories, cascade | indexed |
| status | varchar | `PENDING`, `IN_PROGRESS`, `COMPLETED`, `PARTIALLY_COMPLETED`, `FAILED` |
| branch, commit_sha | varchar null | branch and commit that were scanned |
| started_at, completed_at | timestamptz null | |
| files_discovered, files_eligible, files_stored, files_updated, files_skipped, files_failed, files_deleted | integer | |
| error_message | text null | never contains tokens or file contents |
| created_at | timestamptz | |

## 2. GitHub connection APIs

All need `Authorization: Bearer <token>`.

| Method | Path | Body / query | Result |
|---|---|---|---|
| GET | `/github/account` | | `{connected, github_login, has_token, connected_at, last_synced_at}` |
| POST | `/github/connect` | `{github_token?, github_username?}` (at least one) | Verifies the token with GitHub, stores it encrypted, imports repos. Returns `{added, updated, removed, total}`. |
| POST | `/github/sync` | | Re-import. Adds new, refreshes existing, drops synced repos that vanished from GitHub. Keeps your edits and manually added repos. |
| DELETE | `/github/disconnect` | | Forgets the token, removes synced repos. Manual repos stay. **Nothing changes on GitHub.** |
| GET | `/github/lookup?repo=owner/name` | | Preview a repo from GitHub without saving it |

Errors: `400` bad token or token/username mismatch, `404` unknown GitHub user/repo, `429` GitHub rate limit, `502` GitHub unreachable. A bad GitHub token returns 400, not 401, so the UI does not mistake it for a Rino logout.

## 3. Auth APIs

See `docs/AUTH_STUDY.md`. `/auth/signup`, `/auth/login`, `/auth/logout`, `/auth/logout-all`, `/auth/me`, `/auth/refresh`.

## 4. Repository CRUD

| | Method | Path | Notes |
|---|---|---|---|
| Create | POST | `/repos` | `{"repo": "owner/name"}` or a github.com URL. Fetched from GitHub. `409` if already added, `404` if GitHub can't see it. |
| Read (list) | GET | `/repos?q=&readiness=&limit=&offset=` | `q` searches name and description. `readiness`: `ready`, `not_ready`, `unknown`. |
| Read (one) | GET | `/repos/{id}` | |
| Update | PATCH | `/repos/{id}` | Any of `branch`, `description`, `status`. Empty body gives `422`. |
| Delete | DELETE | `/repos/{id}` | `204`. Removes from Rino only. The GitHub repo is never touched. |

Users only ever see their own repos. Another user's id returns `404`.

## 5. Readiness ("is the GitHub repo ready?")

| Method | Path | |
|---|---|---|
| GET | `/repos/{id}/readiness` | Last stored result, no GitHub call |
| POST | `/repos/{id}/readiness/check` | Ask GitHub now, store, return the updated repo |
| POST | `/repos/readiness/check-all?only_unchecked=true` | Check up to 50 repos, 5 at a time |

A repo is **ready** when every *required* check passes.

| Check | Required | Passes when |
|---|---|---|
| `accessible` | yes | GitHub returns the repo with the stored credentials |
| `not_archived` | yes | Repo is not archived (archived = read-only) |
| `not_disabled` | yes | Repo is not disabled by GitHub |
| `default_branch_exists` | yes | The default branch exists. This is what fails for an empty repo. |
| `has_readme` | no | A README exists |
| `write_access` | no | Token has push permission (needed to open PRs) |

Advisory failures show as warnings and do not make the repo "not ready".

A rate limit or network failure returns an error (`429` / `502`). It is **never** stored as "not ready", so the last good result is kept.

Each full check costs 4 GitHub calls. Unauthenticated GitHub allows 60 calls/hour; authenticated allows 5,000/hour.

## 6. Repository scanner

The scanner reads the repository's working branch (`repositories.branch`), stores supported source files, and never executes repository code.

| Method | Path | |
|---|---|---|
| POST | `/repos/{id}/scan` | Queue a scan. Returns `202` and a `PENDING` scan. `409` if GitHub is not connected or a scan is already running. |
| GET | `/repos/{id}/scan/status` | Latest scan for this repo, or `{scan: null}` if none has run. |
| GET | `/repos/{id}/files?limit=&offset=` | Stored file metadata. Contents are omitted. |

Scan states: `PENDING` → `IN_PROGRESS` → `COMPLETED`, `PARTIALLY_COMPLETED`, or `FAILED`.

- `COMPLETED`: every eligible file was fetched. Files that disappeared from the tree are deleted.
- `PARTIALLY_COMPLETED`: at least one file fetch failed. Existing rows are kept; nothing is deleted.
- `FAILED`: GitHub auth, rate limit, network, missing branch, or another fatal error. Existing rows are kept.

Supported extensions and ignored directories live in `server/scanner_filters.py`. Maximum file size defaults to 1,000,000 bytes (`RINO_SCAN_MAX_FILE_BYTES`).

Errors: `401` not logged in, `404` missing repo or another user's repo, `409` GitHub not connected or scan already running. GitHub failures are stored on the scan row rather than rewriting a previous successful file inventory.
