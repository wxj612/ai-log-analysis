from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.base import ORMModel


class LoginRequest(ORMModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(ORMModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class TokenResponse(ORMModel):
    access_token: str
    token_type: str = "bearer"


class UserRead(ORMModel):
    id: int
    username: str
    created_at: datetime


class HostGroupCreate(ORMModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)


class HostGroupUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class HostGroupRead(ORMModel):
    id: int
    name: str
    description: str


class HostCreate(ORMModel):
    group_id: int
    name: str = Field(min_length=1, max_length=128)
    address: str = Field(min_length=1, max_length=255)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=64)
    credential: str = Field(default="", max_length=8192)
    use_sudo: bool = False


class HostUpdate(ORMModel):
    group_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    address: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, min_length=1, max_length=64)
    credential: str | None = Field(default=None, max_length=8192)
    use_sudo: bool | None = None


class HostRead(ORMModel):
    id: int
    group_id: int
    name: str
    address: str
    port: int
    username: str
    status: str
    use_sudo: bool


class ConnectionTestResult(ORMModel):
    ok: bool
    stage: str
    message: str
    elapsed_ms: int
