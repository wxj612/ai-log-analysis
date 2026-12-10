from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import AiStatus, HostResultStatus, TaskStatus, TriggerType


class CollectionTask(Base):
    __tablename__ = "collection_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("log_sources.id", ondelete="CASCADE"), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(16), default=TriggerType.MANUAL.value, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=TaskStatus.PENDING.value, nullable=False)
    total_hosts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scope_lines: Mapped[int] = mapped_column(Integer, default=2000, nullable=False)
    scope_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    source: Mapped[LogSource] = relationship("LogSource", back_populates="tasks")
    host_results: Mapped[list[TaskHostResult]] = relationship(
        "TaskHostResult", back_populates="task", cascade="all, delete-orphan"
    )
    log_entries: Mapped[list[LogEntry]] = relationship(
        "LogEntry", back_populates="task", cascade="all, delete-orphan"
    )
    patterns: Mapped[list[AbnormalPattern]] = relationship(
        "AbnormalPattern", back_populates="task", cascade="all, delete-orphan"
    )
    report: Mapped[AnalysisReport | None] = relationship(
        "AnalysisReport", back_populates="task", cascade="all, delete-orphan", uselist=False
    )


class TaskHostResult(Base):
    __tablename__ = "task_host_results"
    __table_args__ = (UniqueConstraint("task_id", "host_id", name="uq_task_host"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("collection_tasks.id", ondelete="CASCADE"), nullable=False)
    host_id: Mapped[int] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=HostResultStatus.PENDING.value, nullable=False
    )
    line_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[CollectionTask] = relationship("CollectionTask", back_populates="host_results")
    host: Mapped[Host] = relationship("Host")


class LogEntry(Base):
    __tablename__ = "log_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("collection_tasks.id", ondelete="CASCADE"), nullable=False)
    host_id: Mapped[int] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False)
    ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    level: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_parsed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[CollectionTask] = relationship("CollectionTask", back_populates="log_entries")
    host: Mapped[Host] = relationship("Host")


class AbnormalPattern(Base):
    __tablename__ = "abnormal_patterns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("collection_tasks.id", ondelete="CASCADE"), nullable=False)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    host_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_burst: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    samples: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    task: Mapped[CollectionTask] = relationship("CollectionTask", back_populates="patterns")


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("collection_tasks.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    ai_status: Mapped[str] = mapped_column(String(16), default=AiStatus.PENDING.value, nullable=False)
    root_cause: Mapped[str] = mapped_column(Text, default="", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    suggestions: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    raw_response: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    task: Mapped[CollectionTask] = relationship("CollectionTask", back_populates="report")
    alerts: Mapped[list[AlertRecord]] = relationship(
        "AlertRecord", back_populates="report", cascade="all, delete-orphan"
    )
