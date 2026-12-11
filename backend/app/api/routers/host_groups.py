from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch
from app.db.session import get_session
from app.models.assets import Host, HostGroup, User
from app.schemas.hosts import HostGroupCreate, HostGroupRead, HostGroupUpdate, HostRead

router = APIRouter(prefix="/host-groups", tags=["host-groups"])


@router.get("", response_model=list[HostGroupRead])
async def list_groups(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[HostGroup]:
    return list(await session.scalars(select(HostGroup).order_by(HostGroup.id)))


@router.post("", response_model=HostGroupRead, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: HostGroupCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> HostGroup:
    group = HostGroup(name=payload.name, description=payload.description)
    session.add(group)
    await session.flush()
    await write_audit(session, current_user, "create_host_group", "host_group", str(group.id))
    await session.commit()
    return group


@router.patch("/{group_id}", response_model=HostGroupRead)
async def update_group(
    group_id: int,
    payload: HostGroupUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> HostGroup:
    group = await session.get(HostGroup, group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机组不存在")
    apply_patch(group, payload)
    await write_audit(session, current_user, "update_host_group", "host_group", str(group_id))
    await session.commit()
    return group


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    group = await session.get(HostGroup, group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机组不存在")
    await session.delete(group)
    await write_audit(session, current_user, "delete_host_group", "host_group", str(group_id))
    await session.commit()


@router.get("/{group_id}/hosts", response_model=list[HostRead])
async def list_group_hosts(
    group_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[Host]:
    hosts = await session.scalars(select(Host).where(Host.group_id == group_id).order_by(Host.id))
    return list(hosts)


@router.get("/search", response_model=list[HostGroupRead])
async def search_groups(
    keyword: str = Query(default=""),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[HostGroup]:
    stmt = select(HostGroup).order_by(HostGroup.id)
    if keyword:
        stmt = stmt.where(HostGroup.name.like(f"%{keyword}%"))
    return list(await session.scalars(stmt))
