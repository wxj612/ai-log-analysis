from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.models.enums import ChannelKind
from app.schemas.base import ORMModel


class ScheduleCreate(ORMModel):
    source_id: int
    name: str = Field(min_length=1, max_length=128)
    cron_expr: str = Field(min_length=1, max_length=128)
    enabled: bool = True


class ScheduleUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    cron_expr: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool | None = None


class ScheduleRead(ORMModel):
    id: int
    source_id: int
    name: str
    cron_expr: str
    enabled: bool
    next_fire_at: datetime | None
    last_task_id: int | None


class NotificationChannelCreate(ORMModel):
    group_id: int
    kind: str = ChannelKind.WEBHOOK.value
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        if value not in {item.value for item in ChannelKind}:
            raise ValueError("kind 必须为 dingtalk、feishu、wecom 或 webhook")
        return value


class NotificationChannelUpdate(ORMModel):
    kind: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    config: dict[str, str] | None = None
    enabled: bool | None = None

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str | None) -> str | None:
        if value is not None and value not in {item.value for item in ChannelKind}:
            raise ValueError("kind 必须为 dingtalk、feishu、wecom 或 webhook")
        return value


class NotificationChannelRead(ORMModel):
    id: int
    group_id: int
    kind: str
    name: str
    enabled: bool


class AlertRecordRead(ORMModel):
    id: int
    report_id: int
    channel_id: int
    channel_name: str = ""
    channel_kind: str = ""
    status: str
    retry_count: int
    error_message: str
    created_at: datetime


class AuditLogRead(ORMModel):
    id: int
    user_id: int | None
    action: str
    target_type: str
    target_id: str
    created_at: datetime


class DailyTrendPoint(ORMModel):
    date: str
    task_count: int
    abnormal_count: int
    burst_count: int


class TopPatternSummary(ORMModel):
    template: str
    level: str
    total_count: int
    report_count: int
    latest_report_id: int


class DashboardSummary(ORMModel):
    total_groups: int
    total_hosts: int
    healthy_hosts: int
    abnormal_hosts: int
    unknown_hosts: int
    total_sources: int
    active_schedules: int
    total_reports: int
    failed_tasks_7d: int
    alerts_7d: int
    daily_trends: list[DailyTrendPoint]
    top_patterns: list[TopPatternSummary]
