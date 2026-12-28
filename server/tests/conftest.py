import base64
import hashlib
import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["RINO_SECRET_KEY"] = "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg="  # test-only key
os.environ["RINO_TOKEN_TTL_MINUTES"] = "60"
os.environ["RINO_SESSION_MAX_HOURS"] = "8"
os.environ.setdefault("LOG_LEVEL", "INFO")
os.environ.setdefault(
    "LOG_DIRECTORY", str(Path(__file__).resolve().parents[1] / "logs" / "test")
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import pytest
from fastapi.testclient import TestClient

import github_client
from database import Base, engine
from main import app


class FakeGitHub:
    """Tiny in-memory GitHub. Edit `.repos` / `.tokens` inside a test."""

    def __init__(self):
        self.tokens = {"good-token": "octo"}  # token -> login
        self.users = {"octo", "someone"}
        self.repos = {}  # full_name -> dict(extra fields)
        self.branches = {}  # full_name -> set(branch names)
        self.readmes = set()
        self.trees = {}  # full_name -> list of tree entries
        self.blobs = {}  # sha -> bytes
        self.commits = {}  # (full_name, branch) -> sha
        self.dir_shas = {}  # sha -> (full_name, dir_path)
        self.missing_blobs = set()
        self.truncate_tree = False
        self.network_error = False
        self.rate_limited = False
        self.calls = []
        self.add_repo("octo/alpha", branch=True, readme=True, push=True)
        self.add_repo("octo/beta", branch=True, readme=False, push=False)
        self.add_repo("octo/empty", branch=False, readme=False, push=True)

    def add_repo(self, full_name, branch=True, readme=True, push=True, **extra):
        owner, name = full_name.split("/")
        self.repos[full_name] = {
            "id": abs(hash(full_name)) % 10**6, "name": name, "full_name": full_name,
            "html_url": f"https://github.com/{full_name}", "default_branch": "main",
            "description": f"{name} repo", "language": "Python", "private": False,
            "archived": False, "disabled": False, "permissions": {"push": push},
            **extra,
        }
        self.branches[full_name] = {"main"} if branch else set()
        self.trees.setdefault(full_name, [])
        if branch:
            self.commits[(full_name, "main")] = hashlib.sha1(full_name.encode()).hexdigest()
        if readme:
            self.readmes.add(full_name)

    def add_file(self, full_name, path, content, mode="100644"):
        if isinstance(content, str):
            content = content.encode("utf-8")
        sha = hashlib.sha1(content).hexdigest()
        self.blobs[sha] = content
        entries = [e for e in self.trees.get(full_name, []) if e["path"] != path]
        entries.append({
            "path": path,
            "mode": mode,
            "type": "blob",
            "sha": sha,
            "size": len(content),
        })
        self.trees[full_name] = entries
        parts = path.split("/")
        for i in range(1, len(parts)):
            directory = "/".join(parts[:i])
            self.dir_shas[self._dir_sha(full_name, directory)] = (full_name, directory)
        return sha

    def remove_file(self, full_name, path):
        self.trees[full_name] = [e for e in self.trees.get(full_name, []) if e["path"] != path]

    def _dir_sha(self, full_name, directory):
        return hashlib.sha1(f"{full_name}:{directory}".encode()).hexdigest()

    def _commit_for(self, full_name, ref):
        if (full_name, ref) in self.commits:
            return self.commits[(full_name, ref)]
        for (repo, _branch), sha in self.commits.items():
            if repo == full_name and sha == ref:
                return sha
        return None

    def _recursive_tree(self, full_name):
        entries = list(self.trees.get(full_name, []))
        tree = []
        seen_dirs = set()
        for entry in entries:
            parts = entry["path"].split("/")
            for i in range(1, len(parts)):
                directory = "/".join(parts[:i])
                if directory not in seen_dirs:
                    seen_dirs.add(directory)
                    tree.append({
                        "path": directory,
                        "mode": "040000",
                        "type": "tree",
                        "sha": self._dir_sha(full_name, directory),
                    })
            tree.append(entry)
        return tree

    def _children(self, full_name, prefix=""):
        children = []
        seen = set()
        prefix_slash = f"{prefix}/" if prefix else ""
        for entry in self.trees.get(full_name, []):
            path = entry["path"]
            if prefix and not path.startswith(prefix_slash):
                continue
            rest = path[len(prefix_slash):] if prefix else path
            if "/" in rest:
                directory = rest.split("/", 1)[0]
                full_dir = f"{prefix_slash}{directory}" if prefix else directory
                if full_dir not in seen:
                    seen.add(full_dir)
                    children.append({
                        "path": directory,
                        "mode": "040000",
                        "type": "tree",
                        "sha": self._dir_sha(full_name, full_dir),
                    })
            else:
                children.append({**entry, "path": rest})
        return children

    def _login(self, request):
        auth = request.headers.get("authorization", "")
        if not auth:
            return None, True
        tok = auth.removeprefix("Bearer ")
        return self.tokens.get(tok), tok in self.tokens

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.network_error:
            raise httpx.ConnectError("simulated network failure")
        if self.rate_limited:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, json={})
        login, token_ok = self._login(request)
        if not token_ok:
            return httpx.Response(401, json={"message": "Bad credentials"})
        path = request.url.path

        if path == "/user":
            if login is None:
                return httpx.Response(401, json={})
            return httpx.Response(200, json={"login": login, "id": 1})
        if path == "/user/repos":
            mine = [r for k, r in self.repos.items() if k.startswith(f"{login}/")]
            return httpx.Response(200, json=mine)
        if path.startswith("/users/") and path.endswith("/repos"):
            who = path.split("/")[2]
            if who not in self.users:
                return httpx.Response(404, json={})
            return httpx.Response(200, json=[r for k, r in self.repos.items() if k.startswith(who + "/")])

        parts = path.strip("/").split("/")  # repos/owner/name[/branches/x | /readme]
        if parts[0] == "repos" and len(parts) >= 3:
            full = f"{parts[1]}/{parts[2]}"
            repo = self.repos.get(full)
            if repo is None:
                return httpx.Response(404, json={})
            if len(parts) == 3:
                out = dict(repo)
                if login is None:
                    out.pop("permissions", None)
                return httpx.Response(200, json=out)
            if parts[3] == "branches":
                ok = "/".join(parts[4:]) in self.branches[full]
                return httpx.Response(200 if ok else 404, json={})
            if parts[3] == "readme":
                return httpx.Response(200 if full in self.readmes else 404, json={})
            if parts[3] == "commits" and len(parts) >= 5:
                branch = "/".join(parts[4:])
                sha = self.commits.get((full, branch))
                if not sha:
                    return httpx.Response(404, json={})
                return httpx.Response(200, json={"sha": sha})
            if parts[3] == "git" and len(parts) >= 6 and parts[4] == "trees":
                ref = parts[5]
                recursive = request.url.params.get("recursive") in ("1", "true")
                if self._commit_for(full, ref) or ref in self.branches.get(full, set()):
                    if recursive:
                        return httpx.Response(200, json={
                            "sha": ref,
                            "tree": self._recursive_tree(full),
                            "truncated": self.truncate_tree,
                        })
                    return httpx.Response(200, json={
                        "sha": ref,
                        "tree": self._children(full),
                        "truncated": False,
                    })
                mapped = self.dir_shas.get(ref)
                if mapped and mapped[0] == full:
                    return httpx.Response(200, json={
                        "sha": ref,
                        "tree": self._children(full, mapped[1]),
                        "truncated": False,
                    })
                return httpx.Response(404, json={})
            if parts[3] == "git" and len(parts) >= 6 and parts[4] == "blobs":
                sha = parts[5]
                if sha in self.missing_blobs or sha not in self.blobs:
                    return httpx.Response(404, json={})
                data = self.blobs[sha]
                return httpx.Response(200, json={
                    "sha": sha,
                    "size": len(data),
                    "encoding": "base64",
                    "content": base64.b64encode(data).decode("ascii"),
                })
        return httpx.Response(404, json={})


@pytest.fixture()
def gh():
    fake = FakeGitHub()
    github_client.TRANSPORT = httpx.MockTransport(fake.handler)
    yield fake
    github_client.TRANSPORT = None


@pytest.fixture()
def client(gh):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


def signup(client, username="soumya", password="correct-horse"):
    r = client.post("/auth/signup", json={"username": username, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def auth(client):
    """Signed-up user's Authorization header."""
    tok = signup(client)["access_token"]
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def linked(client, auth):
    """User with GitHub connected via token (3 repos synced)."""
    r = client.post("/github/connect", json={"github_token": "good-token"}, headers=auth)
    assert r.status_code == 200, r.text
    return auth
