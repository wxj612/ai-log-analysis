from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.base import ORMModel


class CollectionTaskCreate(ORMModel):
    source_id: int
    host_ids: list[int] = Field(default_factory=list)
    scope_lines: int | None = Field(default=None, ge=1, le=200000)
    scope_minutes: int | None = Field(default=None, ge=0, le=10080)


class TaskHostResultRead(ORMModel):
    id: int
    task_id: int
    host_id: int
    status: str
    line_count: int
    duration_ms: int
    error_message: str


class CollectionTaskRead(ORMModel):
    id: int
    source_id: int
    trigger_type: str
    status: str
    total_hosts: int
    scope_lines: int
    scope_minutes: int
    error_message: str
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class TaskProgressItem(ORMModel):
    host_id: int
    host_name: str
    status: str
    line_count: int
    duration_ms: int
    error_message: str


class TaskProgress(ORMModel):
    task_id: int
    status: str
    total_hosts: int
    finished_hosts: int
    items: list[TaskProgressItem]
