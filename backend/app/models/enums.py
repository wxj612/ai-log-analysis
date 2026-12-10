from __future__ import annotations

from enum import StrEnum


class HostStatus(StrEnum):
    UNKNOWN = "unknown"
    OK = "ok"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    READ_FAILED = "read_failed"
    CREDENTIAL_ERROR = "credential_error"


class HostResultStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    TIMEOUT = "timeout"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    READ_FAILED = "read_failed"


class TaskStatus(StrEnum):
    PENDING = "pending"
    COLLECTING = "collecting"
    PARSING = "parsing"
    CLUSTERING = "clustering"
    ANALYZING = "analyzing"
    DONE = "done"
    PARTIAL_DONE = "partial_done"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


TERMINAL_TASK_STATUSES = frozenset(
    {
        TaskStatus.DONE,
        TaskStatus.PARTIAL_DONE,
        TaskStatus.FAILED,
        TaskStatus.INTERRUPTED,
    }
)

ALLOWED_TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.COLLECTING, TaskStatus.FAILED, TaskStatus.INTERRUPTED}),
    TaskStatus.COLLECTING: frozenset({TaskStatus.PARSING, TaskStatus.FAILED, TaskStatus.INTERRUPTED}),
    TaskStatus.PARSING: frozenset({TaskStatus.CLUSTERING, TaskStatus.FAILED, TaskStatus.INTERRUPTED}),
    TaskStatus.CLUSTERING: frozenset({TaskStatus.ANALYZING, TaskStatus.FAILED, TaskStatus.INTERRUPTED}),
    TaskStatus.ANALYZING: frozenset(
        {TaskStatus.DONE, TaskStatus.PARTIAL_DONE, TaskStatus.FAILED, TaskStatus.INTERRUPTED}
    ),
    TaskStatus.DONE: frozenset(),
    TaskStatus.PARTIAL_DONE: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.INTERRUPTED: frozenset(),
}


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    FATAL = "FATAL"


ABNORMAL_LEVELS = frozenset({LogLevel.WARN, LogLevel.ERROR, LogLevel.FATAL})

LEVEL_ORDER = {
    LogLevel.DEBUG: 10,
    LogLevel.INFO: 20,
    LogLevel.WARN: 30,
    LogLevel.ERROR: 40,
    LogLevel.FATAL: 50,
}


class RuleKind(StrEnum):
    SINGLE = "single"
    MULTILINE = "multiline"


class TriggerType(StrEnum):
    MANUAL = "manual"
    SCHEDULE = "schedule"


class AiStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


class ChannelKind(StrEnum):
    DINGTALK = "dingtalk"
    FEISHU = "feishu"
    WECOM = "wecom"
    WEBHOOK = "webhook"


class AlertStatus(StrEnum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
