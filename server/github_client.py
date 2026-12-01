"""Thin async wrapper around the GitHub REST API."""
import asyncio
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote

import httpx

import config

# Tests assign an httpx.MockTransport here.
TRANSPORT: Optional[httpx.AsyncBaseTransport] = None

MAX_PAGES = 10  # 10 x 100 = 1000 repos per sync

_REPO_RE = re.compile(
    r"^(?:(?:https?://)?(?:www\.)?github\.com/)?"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def parse_repo_ref(ref: str) -> str:
    """'owner/name' or a github.com URL -> 'owner/name'."""
    m = _REPO_RE.match(ref.strip())
    if not m:
        raise ValueError("Use 'owner/name' or a https://github.com/owner/name URL")
    return f"{m.group(1)}/{m.group(2)}"


def normalize_repo(r: dict) -> dict:
    return {
        "github_id": r.get("id"),
        "name": r["name"],
        "full_name": r["full_name"],
        "url": r["html_url"],
        "default_branch": r.get("default_branch") or "main",
        "description": r.get("description"),
        "language": r.get("language"),
        "is_private": bool(r.get("private")),
        "is_archived": bool(r.get("archived")),
    }


class GitHubClient:
    def __init__(self, token: Optional[str] = None):
        self.token = token
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "rino-git",
        }
        if token:
            self._headers["Authorization"] = f"Bearer {token}"

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=config.GITHUB_API_URL,
            headers=self._headers,
            timeout=15.0,
            transport=TRANSPORT,
        )

    @staticmethod
    def _raise_if_rate_limited(resp: httpx.Response) -> None:
        if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
            raise GitHubError(429, "GitHub rate limit reached. Try again later.")

    async def _get(self, client: httpx.AsyncClient, path: str, **params) -> httpx.Response:
        try:
            resp = await client.get(path, params=params or None)
        except httpx.HTTPError as exc:
            raise GitHubError(502, f"Could not reach GitHub: {exc.__class__.__name__}")
        self._raise_if_rate_limited(resp)
        return resp

    # ---- account ---------------------------------------------------------
    async def get_authenticated_user(self) -> dict:
        async with self._client() as c:
            resp = await self._get(c, "/user")
        if resp.status_code == 401:
            raise GitHubError(401, "GitHub rejected the token (invalid or expired).")
        if resp.status_code != 200:
            raise GitHubError(502, f"GitHub returned {resp.status_code} for /user")
        return resp.json()

    # ---- repositories ----------------------------------------------------
    async def list_repos(self, login: str) -> list[dict]:
        """All repos for the token owner (incl. private) or, without a token,
        the public repos of `login`."""
        if self.token:
            path = "/user/repos"
            params = {
                "per_page": 100,
                "sort": "updated",
                "affiliation": "owner,collaborator,organization_member",
            }
        else:
            path = f"/users/{quote(login)}/repos"
            params = {"per_page": 100, "sort": "updated"}

        out: list[dict] = []
        async with self._client() as c:
            for page in range(1, MAX_PAGES + 1):
                resp = await self._get(c, path, page=page, **params)
                if resp.status_code == 404:
                    raise GitHubError(404, f"GitHub user '{login}' not found.")
                if resp.status_code == 401:
                    raise GitHubError(401, "GitHub rejected the token (invalid or expired).")
                if resp.status_code != 200:
                    raise GitHubError(502, f"GitHub returned {resp.status_code} listing repos")
                batch = resp.json()
                out.extend(batch)
                if len(batch) < 100:
                    break
        return out

    async def get_repo(self, full_name: str) -> dict:
        async with self._client() as c:
            resp = await self._get(c, f"/repos/{full_name}")
        if resp.status_code == 404:
            raise GitHubError(404, f"Repository '{full_name}' not found, or not visible to this account.")
        if resp.status_code == 401:
            raise GitHubError(401, "GitHub rejected the token (invalid or expired).")
        if resp.status_code != 200:
            raise GitHubError(502, f"GitHub returned {resp.status_code} for {full_name}")
        return resp.json()

    # ---- readiness -------------------------------------------------------
    async def check_readiness(self, full_name: str) -> dict:
        """Live readiness check.

        Required checks decide `ready`; advisory ones (required=False) only warn.
        Raises GitHubError for rate limits / network problems so a transient
        failure is never stored as "not ready".
        """
        checks: list[dict] = []

        def add(name: str, passed: bool, detail: str, required: bool = True) -> None:
            checks.append({"name": name, "passed": passed, "detail": detail, "required": required})

        repo_info: Optional[dict] = None
        async with self._client() as c:
            resp = await self._get(c, f"/repos/{full_name}")
            if resp.status_code == 200:
                data = resp.json()
                repo_info = normalize_repo(data)
                add("accessible", True, "Repository is reachable with the stored credentials")
                add("not_archived", not data.get("archived"),
                    "Repository is archived (read-only)" if data.get("archived") else "Repository is not archived")
                add("not_disabled", not data.get("disabled"),
                    "Repository is disabled on GitHub" if data.get("disabled") else "Repository is enabled")

                branch = repo_info["default_branch"]
                branch_resp, readme_resp = await asyncio.gather(
                    self._get(c, f"/repos/{full_name}/branches/{quote(branch, safe='/')}"),
                    self._get(c, f"/repos/{full_name}/readme"),
                )
                add("default_branch_exists", branch_resp.status_code == 200,
                    f"Default branch '{branch}' exists" if branch_resp.status_code == 200
                    else f"Default branch '{branch}' not found. The repository is probably empty")
                add("has_readme", readme_resp.status_code == 200,
                    "README found" if readme_resp.status_code == 200 else "No README",
                    required=False)
                perms = data.get("permissions") or {}
                can_push = bool(perms.get("push"))
                add("write_access", can_push,
                    "Token can push (Rino can open PRs)" if can_push
                    else "No write access: Rino can read but not open PRs",
                    required=False)
            elif resp.status_code == 404:
                add("accessible", False,
                    "Not found. The repo was deleted, renamed, or is private and the token cannot see it")
            elif resp.status_code == 401:
                add("accessible", False, "GitHub rejected the stored token (invalid or expired)")
            elif resp.status_code == 403:
                add("accessible", False, "Access forbidden (repo blocked, or the token lacks permission)")
            else:
                raise GitHubError(502, f"GitHub returned {resp.status_code} for {full_name}")

        ready = all(ch["passed"] for ch in checks if ch["required"])
        return {
            "state": "ready" if ready else "not_ready",
            "checked_at": datetime.now(timezone.utc),
            "checks": checks,
            "repo": repo_info,
        }
