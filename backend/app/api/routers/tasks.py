from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_session, get_session_factory
from app.models.assets import User
from app.models.enums import TERMINAL_TASK_STATUSES, HostResultStatus
from app.models.tasks import AnalysisReport, CollectionTask, TaskHostResult
from app.schemas.tasks import CollectionTaskCreate, CollectionTaskRead, TaskHostResultRead
from app.services.orchestrator import TaskStateError, get_orchestrator

router = APIRouter(prefix="/collection-tasks", tags=["collection-tasks"])

_TERMINAL_VALUES = {s.value for s in TERMINAL_TASK_STATUSES}


@router.get("", response_model=list[CollectionTaskRead])
async def list_tasks(
    source_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[CollectionTask]:
    stmt = select(CollectionTask).order_by(CollectionTask.id.desc()).limit(limit)
    if source_id is not None:
        stmt = stmt.where(CollectionTask.source_id == source_id)
    return list(await session.scalars(stmt))


@router.post("", response_model=CollectionTaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: CollectionTaskCreate,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> CollectionTask:
    orchestrator = get_orchestrator()
    try:
        task_id = await orchestrator.create_task(
            source_id=payload.source_id,
            host_ids=payload.host_ids,
            scope_lines=payload.scope_lines,
            scope_minutes=payload.scope_minutes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="日志源不存在") from exc
    task = await session.get(CollectionTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="任务创建失败")
    asyncio.create_task(orchestrator.run_task(task_id))
    return task


@router.get("/{task_id}", response_model=CollectionTaskRead)
async def get_task(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> CollectionTask:
    task = await session.get(CollectionTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return task


@router.get("/{task_id}/report-id")
async def get_task_report_id(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> dict[str, int | None]:
    report_id = await session.scalar(select(AnalysisReport.id).where(AnalysisReport.task_id == task_id))
    return {"report_id": report_id}


@router.get("/{task_id}/hosts", response_model=list[TaskHostResultRead])
async def get_task_hosts(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[TaskHostResult]:
    return list(
        await session.scalars(
            select(TaskHostResult).where(TaskHostResult.task_id == task_id).order_by(TaskHostResult.host_id)
        )
    )


@router.post("/{task_id}/retry-failed", response_model=CollectionTaskRead)
async def retry_failed_hosts(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> CollectionTask:
    task = await session.get(CollectionTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    orchestrator = get_orchestrator()
    if orchestrator.is_running(task_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="任务正在执行中")
    failed = await session.scalar(
        select(TaskHostResult.id)
        .where(TaskHostResult.task_id == task_id, TaskHostResult.status != HostResultStatus.SUCCESS.value)
        .limit(1)
    )
    if failed is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该任务没有失败的主机")
    try:
        asyncio.create_task(orchestrator.retry_failed_hosts(task_id))
    except TaskStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return task


@router.get("/{task_id}/stream")
async def stream_task_progress(
    task_id: int,
    _: User = Depends(get_current_user),
) -> StreamingResponse:
    orchestrator = get_orchestrator()
    session_factory = get_session_factory()

    async def event_stream():
        for _ in range(900):  # 最长 15 分钟自动结束连接，防止句柄泄漏
            items = await orchestrator.load_progress(task_id)
            payload = json.dumps([item.model_dump() for item in items], ensure_ascii=False, default=str)
            yield f"data: {payload}\n\n"
            async with session_factory() as session:
                task_status = await session.scalar(
                    select(CollectionTask.status).where(CollectionTask.id == task_id)
                )
            if task_status is None or (task_status in _TERMINAL_VALUES and not orchestrator.is_running(task_id)):
                break
            await asyncio.sleep(1)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
