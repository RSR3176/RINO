import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


class Credentials(BaseModel):
    username: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip()
        if not _USERNAME_RE.match(v):
            raise ValueError("Username must be 3-32 characters: letters, digits, _ . -")
        return v


class LoginRequest(BaseModel):
    # No length rules on login: never reveal the password policy to attackers.
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    github_login: Optional[str] = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    expires_in: int  # seconds
    session_expires_at: datetime  # hard cap, cannot be refreshed past this
    user: UserOut


class MeOut(BaseModel):
    user: UserOut
    token_expires_at: datetime
    session_expires_at: datetime


class GitHubConnectIn(BaseModel):
    github_username: Optional[str] = Field(default=None, max_length=64)
    github_token: Optional[str] = Field(default=None, max_length=255)


class GitHubAccountOut(BaseModel):
    connected: bool
    github_login: Optional[str] = None
    has_token: bool = False
    connected_at: Optional[datetime] = None
    last_synced_at: Optional[datetime] = None


class CheckOut(BaseModel):
    name: str
    passed: bool
    detail: str
    required: bool


class ReadinessOut(BaseModel):
    state: Literal["unknown", "ready", "not_ready"]
    checked_at: Optional[datetime] = None
    checks: list[CheckOut] = []


class RepoOut(BaseModel):
    id: int
    name: str
    full_name: str
    url: str
    description: Optional[str]
    language: Optional[str]
    is_private: bool
    is_archived: bool
    default_branch: str
    branch: str
    status: str
    source: str
    readiness: ReadinessOut
    created_at: datetime
    updated_at: datetime


class RepoList(BaseModel):
    total: int
    items: list[RepoOut]


class RepoCreate(BaseModel):
    repo: str = Field(description="'owner/name' or a github.com URL")


class RepoUpdate(BaseModel):
    branch: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    status: Optional[Literal["Connected", "Paused"]] = None


class SyncOut(BaseModel):
    message: str
    added: int
    updated: int
    removed: int
    total: int

class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)
