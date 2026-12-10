from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import HostStatus, RuleKind


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class HostGroup(Base):
    __tablename__ = "host_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    hosts: Mapped[list[Host]] = relationship("Host", back_populates="group", cascade="all, delete-orphan")
    log_sources: Mapped[list[LogSource]] = relationship(
        "LogSource", back_populates="group", cascade="all, delete-orphan"
    )
    channels: Mapped[list[NotificationChannel]] = relationship(
        "NotificationChannel", back_populates="group", cascade="all, delete-orphan"
    )


class Host(Base):
    __tablename__ = "hosts"
    __table_args__ = (UniqueConstraint("group_id", "address", "username", name="uq_host_group_address_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("host_groups.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    credential_cipher: Mapped[str] = mapped_column(Text, default="", nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=HostStatus.UNKNOWN.value, nullable=False)
    use_sudo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    group: Mapped[HostGroup] = relationship("HostGroup", back_populates="hosts")


class ParsingRule(Base):
    __tablename__ = "parsing_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default=RuleKind.SINGLE.value, nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp_format: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    level_mapping: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    continuation_pattern: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    log_sources: Mapped[list[LogSource]] = relationship("LogSource", back_populates="rule")


class LogSource(Base):
    __tablename__ = "log_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("host_groups.id", ondelete="CASCADE"), nullable=False)
    rule_id: Mapped[int] = mapped_column(ForeignKey("parsing_rules.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    scope_lines: Mapped[int] = mapped_column(Integer, default=2000, nullable=False)
    scope_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    group: Mapped[HostGroup] = relationship("HostGroup", back_populates="log_sources")
    rule: Mapped[ParsingRule] = relationship("ParsingRule", back_populates="log_sources")
    tasks: Mapped[list[CollectionTask]] = relationship(
        "CollectionTask", back_populates="source", cascade="all, delete-orphan"
    )
    schedules: Mapped[list[Schedule]] = relationship(
        "Schedule", back_populates="source", cascade="all, delete-orphan"
    )

