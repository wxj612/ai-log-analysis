from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch
from app.db.session import get_session
from app.models.assets import HostGroup, LogSource, ParsingRule, User
from app.schemas.rules import LogSourceCreate, LogSourceRead, LogSourceUpdate

router = APIRouter(prefix="/log-sources", tags=["log-sources"])


@router.get("", response_model=list[LogSourceRead])
async def list_sources(
    group_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[LogSource]:
    stmt = select(LogSource).order_by(LogSource.id)
    if group_id is not None:
        stmt = stmt.where(LogSource.group_id == group_id)
    return list(await session.scalars(stmt))


@router.post("", response_model=LogSourceRead, status_code=status.HTTP_201_CREATED)
async def create_source(
    payload: LogSourceCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> LogSource:
    if await session.get(HostGroup, payload.group_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="主机组不存在")
    if await session.get(ParsingRule, payload.rule_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="解析规则不存在")
    source = LogSource(**payload.model_dump())
    session.add(source)
    await session.flush()
    await write_audit(session, current_user, "create_log_source", "log_source", str(source.id))
    await session.commit()
    return source


@router.get("/{source_id}", response_model=LogSourceRead)
async def get_source(
    source_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> LogSource:
    source = await session.get(LogSource, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志源不存在")
    return source


@router.patch("/{source_id}", response_model=LogSourceRead)
async def update_source(
    source_id: int,
    payload: LogSourceUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> LogSource:
    source = await session.get(LogSource, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志源不存在")
    apply_patch(source, payload)
    await write_audit(session, current_user, "update_log_source", "log_source", str(source_id))
    await session.commit()
    return source


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(
    source_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    source = await session.get(LogSource, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志源不存在")
    await session.delete(source)
    await write_audit(session, current_user, "delete_log_source", "log_source", str(source_id))
    await session.commit()
