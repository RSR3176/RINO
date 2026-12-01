# Rino: auth study

Deliverable 3 (auth APIs, session length, mechanism comparison) and 4 (simple token with expiry).

## What Rino needs from auth

- Users sign up and log in with a username and password.
- **Logout must actually end the session.** Not just "the browser forgets the token".
- One backend, one database, one React client. No third-party apps calling the API.
- Rino holds the user's GitHub token, so a stolen Rino session is a path to their private repos. Revocation matters more than speed.

## Mechanisms compared

| Mechanism | How it works | Real logout? | DB lookup per request | Fit for Rino |
|---|---|---|---|---|
| HTTP Basic | Username and password sent on every request | No (nothing to revoke) | Yes | No. Password travels constantly. |
| Server session + cookie | Server stores session, browser holds an opaque ID in an httpOnly cookie | Yes, delete the row | Yes | Good, but needs CSRF protection and cookie/CORS setup across `:3000` and `:8000`. |
| **Opaque bearer token (chosen)** | Random string; server stores its hash with an expiry; client sends `Authorization: Bearer` | **Yes, mark revoked** | Yes | **Best match.** Simple, revocable, no CSRF (header is not sent automatically). |
| JWT (self-contained) | Signed token with `exp` inside; server verifies the signature only | **No**, valid until `exp` unless you keep a denylist | No | Its one advantage (no lookup) disappears once you add a denylist for logout. |
| JWT + refresh token | Short JWT (minutes) plus a long refresh token stored server-side | Partly (refresh token revoked, JWT lives a few minutes) | Only on refresh | Reasonable at scale, more moving parts than Rino needs. |
| API key / PAT | Long-lived secret per user or app | Yes (delete key) | Yes | For scripts, not interactive login. Later, for Rino's CLI/agent. |
| OAuth2 / OIDC ("Login with GitHub") | Delegate login to an identity provider | Local session still needed | Depends | A good later step: removes passwords entirely and gives a proper GitHub grant. |

**Decision:** opaque bearer token. Logout is mandatory, and with a single service the database lookup costs nothing, so JWT's statelessness buys nothing here.

## How long a user stays connected

| Setting | Default | Env var | Meaning |
|---|---|---|---|
| Access token lifetime | 60 min | `RINO_TOKEN_TTL_MINUTES` | Each token dies this long after it is issued. Idle or not. |
| Extend | on demand | n/a | `POST /auth/refresh` swaps the token for a new one and kills the old one (rotation). The UI has an **Extend** button. |
| Hard session cap | 8 h | `RINO_SESSION_MAX_HOURS` | Measured from the original login. Refresh is refused after this, and a refreshed token never outlives it. |

So: **an hour if the user does nothing, up to 8 hours if they keep extending.** Then they log in again.

Client side, `App.js` also sets a timer for the token's expiry and returns to the login screen when it fires. Any `401` from the API does the same.

Reasoning for the numbers: short enough that a leaked token goes stale quickly, long enough that a working session is not interrupted mid-task. Both are env-configurable.

## Implemented endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/signup` | no | Create user, returns a token (user is logged in) |
| POST | `/auth/login` | no | Returns `access_token`, `expires_at`, `expires_in`, `session_expires_at` |
| POST | `/auth/logout` | yes | **Revokes the token used for this call** |
| POST | `/auth/logout-all` | yes | Revokes every live token for the user (all devices) |
| GET | `/auth/me` | yes | Current user and both expiry times |
| POST | `/auth/refresh` | yes | Rotate to a fresh token (bounded by the hard cap) |

Token response:

```json
{
  "access_token": "rino_...",
  "token_type": "bearer",
  "expires_at": "2026-12-01T17:41:00Z",
  "expires_in": 3600,
  "session_expires_at": "2026-12-02T01:41:00Z",
  "user": { "id": 1, "username": "soumya", "github_login": null }
}
```

401 messages the client can tell apart: `Not authenticated`, `Invalid token`, `Token has been logged out`, `Token expired`.

## How the pieces are protected

| Asset | Handling |
|---|---|
| Password | scrypt with a random per-user salt (stdlib, no extra dependency). Never stored or logged in plain text. |
| Access token | 32 random bytes (`secrets.token_urlsafe`), prefixed `rino_`. **Only its SHA-256 is stored**, so a database leak does not leak live sessions. |
| GitHub token | Encrypted at rest with Fernet (`RINO_SECRET_KEY`, or an auto-generated `server/.secret_key`, git-ignored). Never returned by any endpoint. |
| Login errors | Same message and same scrypt cost for "no such user" and "wrong password", so usernames cannot be probed. |
| CORS | Explicit origin list (`RINO_CORS_ORIGINS`), no wildcard, no cookies. |

## Where the client keeps the token

| Option | XSS can steal it? | CSRF risk | Survives refresh |
|---|---|---|---|
| Memory only | Harder | None | No (logged out on reload) |
| `sessionStorage` | Yes | None | Per tab |
| **`localStorage` (current)** | Yes | None | Yes |
| httpOnly cookie | No | Yes (needs SameSite and CSRF token) | Yes |

Current choice is `localStorage` because it is the simplest thing that works and the 60 min expiry limits the damage. React escapes output by default, so XSS risk is low but not zero. If Rino goes public, move to an httpOnly cookie.

## GitHub credentials are a separate question

Logging in to Rino and giving Rino access to GitHub are different things.

| Option | Pros | Cons |
|---|---|---|
| **Personal access token (current)** | Works today, user controls scope | User must create and paste it; no automatic expiry handling |
| OAuth App ("Login with GitHub") | No pasting; revocable from GitHub | Broad scopes (`repo` grants all repos) |
| GitHub App | Per-repo install, short-lived tokens, best fit for something that opens PRs | Most setup |

For the current PAT: a fine-grained token needs **Contents** and **Pull requests** (read/write) on the chosen repos; a classic token needs the `repo` scope. Rino works read-only without write access, and the readiness check reports it as an advisory warning.

For Rino's real use (an agent that fixes bugs and opens PRs), a **GitHub App** is the better long-term answer.

## Not built yet

- Login rate limiting / lockout (add before exposing publicly)
- Password reset and email verification
- HTTPS (required in any deployment: tokens are bearer secrets)
- Cleanup job for expired `auth_tokens` rows
- Per-user login history
