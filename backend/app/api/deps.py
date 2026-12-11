from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthError, decode_access_token
from app.db.session import get_session
from app.models.assets import User
from app.models.ops import AuditLog

bearer_scheme = HTTPBearer(auto_error=False)

CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="缺少有效访问令牌",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    if credentials is None:
        raise CREDENTIALS_EXCEPTION
    try:
        username = decode_access_token(credentials.credentials)
    except AuthError:
        raise CREDENTIALS_EXCEPTION
    user = await session.scalar(select(User).where(User.username == username))
    if user is None:
        raise CREDENTIALS_EXCEPTION
    return user


async def write_audit(
    session: AsyncSession,
    user: User | None,
    action: str,
    target_type: str = "",
    target_id: str = "",
) -> None:
    session.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
        )
    )
