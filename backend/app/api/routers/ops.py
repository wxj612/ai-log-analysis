from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch, dumps
from app.core.crypto import CredentialDecryptError, get_cipher
from app.db.session import get_session
from app.models.assets import Host, HostGroup, LogSource, User
from app.models.enums import HostStatus, TaskStatus, TriggerType
from app.models.ops import AlertRecord, AuditLog, NotificationChannel, Schedule
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask
from app.schemas.ops import (
    AlertRecordRead,
    AuditLogRead,
    DailyTrendPoint,
    DashboardSummary,
    NotificationChannelCreate,
    NotificationChannelRead,
    NotificationChannelUpdate,
    ScheduleCreate,
    ScheduleRead,
    ScheduleUpdate,
    TopPatternSummary,
)
from app.services.notifier import send_once
from app.services.orchestrator import get_orchestrator
from app.services.scheduler import InspectionScheduler, SchedulerError

schedules_router = APIRouter(prefix="/schedules", tags=["schedules"])
channels_router = APIRouter(prefix="/notification-channels", tags=["notification-channels"])
audit_router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])
dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def get_scheduler() -> InspectionScheduler:
    from app.main import _scheduler

    return _scheduler


@schedules_router.get("", response_model=list[ScheduleRead])
async def list_schedules(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[Schedule]:
    return list(await session.scalars(select(Schedule).order_by(Schedule.id)))


@schedules_router.post("", response_model=ScheduleRead, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    payload: ScheduleCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Schedule:
    if await session.get(LogSource, payload.source_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="日志源不存在")
    schedule = Schedule(**payload.model_dump())
    session.add(schedule)
    await session.flush()
    if payload.enabled:
        try:
            get_scheduler()._add(schedule.id, payload.cron_expr)
        except SchedulerError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        schedule.next_fire_at = get_scheduler().next_fire_time(schedule.id)
    await write_audit(session, current_user, "create_schedule", "schedule", str(schedule.id))
    await session.commit()
    return schedule


@schedules_router.patch("/{schedule_id}", response_model=ScheduleRead)
async def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Schedule:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检任务不存在")
    enabled = payload.enabled
    cron_expr = payload.cron_expr
    apply_patch(schedule, payload)
    if enabled is False:
        get_scheduler().remove(schedule_id)
        schedule.next_fire_at = None
    elif enabled is True or cron_expr is not None:
        if not schedule.enabled:
            schedule.enabled = True
        try:
            get_scheduler()._add(schedule.id, schedule.cron_expr)
        except SchedulerError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        schedule.next_fire_at = get_scheduler().next_fire_time(schedule.id)
    await write_audit(session, current_user, "update_schedule", "schedule", str(schedule_id))
    await session.commit()
    return schedule


@schedules_router.post("/{schedule_id}/trigger")
async def trigger_schedule_now(
    schedule_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, int]:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检任务不存在")
    orchestrator = get_orchestrator()
    try:
        task_id = await orchestrator.create_task(
            source_id=schedule.source_id,
            host_ids=[],
            trigger_type=TriggerType.SCHEDULE.value,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    schedule.last_task_id = task_id
    await write_audit(session, current_user, "trigger_schedule", "schedule", str(schedule_id))
    await session.commit()
    asyncio.create_task(orchestrator.run_task(task_id))
    return {"task_id": task_id}


@schedules_router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(
    schedule_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检任务不存在")
    get_scheduler().remove(schedule_id)
    await session.delete(schedule)
    await write_audit(session, current_user, "delete_schedule", "schedule", str(schedule_id))
    await session.commit()


@channels_router.get("", response_model=list[NotificationChannelRead])
async def list_channels(
    group_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[NotificationChannel]:
    stmt = select(NotificationChannel).order_by(NotificationChannel.id)
    if group_id is not None:
        stmt = stmt.where(NotificationChannel.group_id == group_id)
    return list(await session.scalars(stmt))


@channels_router.get("/alerts", response_model=list[AlertRecordRead])
async def list_alert_records(
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[AlertRecordRead]:
    rows = (
        await session.execute(
            select(AlertRecord, NotificationChannel.name, NotificationChannel.kind)
            .outerjoin(NotificationChannel, NotificationChannel.id == AlertRecord.channel_id)
            .order_by(AlertRecord.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        AlertRecordRead(
            id=rec.id,
            report_id=rec.report_id,
            channel_id=rec.channel_id,
            channel_name=ch_name or f"channel-{rec.channel_id}",
            channel_kind=ch_kind or "",
            status=rec.status,
            retry_count=rec.retry_count,
            error_message=rec.error_message,
            created_at=rec.created_at,
        )
        for rec, ch_name, ch_kind in rows
    ]


@channels_router.post("", response_model=NotificationChannelRead, status_code=status.HTTP_201_CREATED)
async def create_channel(
    payload: NotificationChannelCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> NotificationChannel:
    if await session.get(HostGroup, payload.group_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="主机组不存在")
    channel = NotificationChannel(
        group_id=payload.group_id,
        kind=payload.kind,
        name=payload.name,
        config_cipher=get_cipher().encrypt(dumps(payload.config)) if payload.config else "",
        enabled=payload.enabled,
    )
    session.add(channel)
    await session.flush()
    await write_audit(session, current_user, "create_channel", "channel", str(channel.id))
    await session.commit()
    return channel


@channels_router.patch("/{channel_id}", response_model=NotificationChannelRead)
async def update_channel(
    channel_id: int,
    payload: NotificationChannelUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> NotificationChannel:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    config = payload.config
    apply_patch(channel, payload.model_copy(update={"config": None}))
    if config is not None:
        channel.config_cipher = get_cipher().encrypt(dumps(config)) if config else ""
    await write_audit(session, current_user, "update_channel", "channel", str(channel_id))
    await session.commit()
    return channel


@channels_router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(
    channel_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    await session.delete(channel)
    await write_audit(session, current_user, "delete_channel", "channel", str(channel_id))
    await session.commit()


@channels_router.post("/{channel_id}/test")
async def test_channel(
    channel_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    try:
        config = json.loads(get_cipher().decrypt(channel.config_cipher)) if channel.config_cipher else {}
    except (CredentialDecryptError,) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="渠道配置解密失败") from exc
    if not isinstance(config, dict):
        config = {}
    try:
        await send_once(channel, config, "ai-log-analysis 渠道连通性测试")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"发送失败: {exc}") from exc
    return {"ok": True, "message": "渠道连通性正常"}


@audit_router.get("", response_model=list[AuditLogRead])
async def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=1000),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[AuditLog]:
    return list(await session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)))


@dashboard_router.get("/summary", response_model=DashboardSummary)
async def get_dashboard_summary(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> DashboardSummary:
    total_groups = int(await session.scalar(select(func.count(HostGroup.id))) or 0)
    hosts = list(await session.scalars(select(Host)))
    total_hosts = len(hosts)
    healthy_hosts = sum(1 for h in hosts if h.status == HostStatus.OK.value)
    unknown_hosts = sum(1 for h in hosts if h.status == HostStatus.UNKNOWN.value)
    abnormal_hosts = total_hosts - healthy_hosts - unknown_hosts

    total_sources = int(await session.scalar(select(func.count(LogSource.id))) or 0)
    active_schedules = int(
        await session.scalar(select(func.count(Schedule.id)).where(Schedule.enabled == True)) or 0  # noqa: E712
    )
    total_reports = int(await session.scalar(select(func.count(AnalysisReport.id))) or 0)

    now = datetime.now(timezone.utc)
    since_7d = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)

    recent_tasks = list(
        await session.scalars(select(CollectionTask).where(CollectionTask.created_at >= since_7d))
    )
    failed_tasks_7d = sum(1 for t in recent_tasks if t.status == TaskStatus.FAILED.value)
    alerts_7d = int(
        await session.scalar(select(func.count(AlertRecord.id)).where(AlertRecord.created_at >= since_7d)) or 0
    )

    recent_task_ids = [t.id for t in recent_tasks]
    recent_patterns: list[AbnormalPattern] = []
    if recent_task_ids:
        recent_patterns = list(
            await session.scalars(select(AbnormalPattern).where(AbnormalPattern.task_id.in_(recent_task_ids)))
        )
    task_day_map: dict[int, str] = {}
    day_tasks: dict[str, int] = {}
    day_abnormals: dict[str, int] = {}
    day_bursts: dict[str, int] = {}
    for offset in range(7):
        day_str = (since_7d + timedelta(days=offset)).strftime("%Y-%m-%d")
        day_tasks[day_str] = 0
        day_abnormals[day_str] = 0
        day_bursts[day_str] = 0
    for task in recent_tasks:
        created = task.created_at if task.created_at.tzinfo else task.created_at.replace(tzinfo=timezone.utc)
        day_str = created.astimezone(timezone.utc).strftime("%Y-%m-%d")
        task_day_map[task.id] = day_str
        if day_str in day_tasks:
            day_tasks[day_str] += 1
    for pat in recent_patterns:
        day_str = task_day_map.get(pat.task_id, "")
        if day_str in day_abnormals:
            day_abnormals[day_str] += pat.count
            if pat.is_burst:
                day_bursts[day_str] += 1

    daily_trends = [
        DailyTrendPoint(
            date=day,
            task_count=day_tasks[day],
            abnormal_count=day_abnormals[day],
            burst_count=day_bursts[day],
        )
        for day in sorted(day_tasks.keys())
    ]

    # Top 高频异常模式（跨最近 50 份报告聚合）
    top_rows = (
        await session.execute(
            select(AbnormalPattern, AnalysisReport.id)
            .join(AnalysisReport, AnalysisReport.task_id == AbnormalPattern.task_id)
            .order_by(AnalysisReport.id.desc())
            .limit(300)
        )
    ).all()
    agg: dict[str, TopPatternSummary] = {}
    for pat, rep_id in top_rows:
        item = agg.get(pat.template)
        if item is None:
            agg[pat.template] = TopPatternSummary(
                template=pat.template[:300],
                level=pat.level,
                total_count=pat.count,
                report_count=1,
                latest_report_id=rep_id,
            )
        else:
            item.total_count += pat.count
            item.report_count += 1
            if rep_id > item.latest_report_id:
                item.latest_report_id = rep_id
    top_patterns = sorted(agg.values(), key=lambda x: x.total_count, reverse=True)[:8]

    return DashboardSummary(
        total_groups=total_groups,
        total_hosts=total_hosts,
        healthy_hosts=healthy_hosts,
        abnormal_hosts=abnormal_hosts,
        unknown_hosts=unknown_hosts,
        total_sources=total_sources,
        active_schedules=active_schedules,
        total_reports=total_reports,
        failed_tasks_7d=failed_tasks_7d,
        alerts_7d=alerts_7d,
        daily_trends=daily_trends,
        top_patterns=top_patterns,
    )
