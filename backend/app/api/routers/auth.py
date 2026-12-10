from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_session
from app.models.assets import User
from app.schemas.hosts import ChangePasswordRequest, LoginRequest, TokenResponse, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

LOGIN_WINDOW_SECONDS = 300
LOGIN_MAX_FAILURES = 10
_login_failures: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(key: str) -> None:
    now = time.monotonic()
    bucket = _login_failures[key]
    while bucket and now - bucket[0] > LOGIN_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= LOGIN_MAX_FAILURES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录失败次数过多，请 5 分钟后再试",
        )


def _record_failure(key: str) -> None:
    _login_failures[key].append(time.monotonic())


def _clear_failures(key: str) -> None:
    _login_failures.pop(key, None)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{payload.username}"
    _check_rate_limit(rate_key)
    user = await session.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        _record_failure(rate_key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码错误")
    _clear_failures(rate_key)
    await write_audit(session, user, "login", "user", str(user.id))
    await session.commit()
    return TokenResponse(access_token=create_access_token(user.username))


@router.get("/me", response_model=UserRead)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原密码错误")
    if payload.old_password == payload.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="新密码不能与原密码相同")
    current_user.password_hash = hash_password(payload.new_password)
    await write_audit(session, current_user, "change_password", "user", str(current_user.id))
    await session.commit()
    return {"ok": True, "message": "密码修改成功"}
