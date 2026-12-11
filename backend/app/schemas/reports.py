from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.base import ORMModel
from app.schemas.tasks import TaskProgressItem


class AbnormalPatternRead(ORMModel):
    id: int
    task_id: int
    template: str
    level: str
    count: int
    host_count: int
    first_seen: datetime | None
    last_seen: datetime | None
    is_burst: bool
    samples: str


class ReportListItem(ORMModel):
    id: int
    task_id: int
    ai_status: str
    created_at: datetime
    task_status: str = ""
    group_name: str = ""
    source_name: str = ""
    pattern_count: int = 0


class ReportRead(ORMModel):
    id: int
    task_id: int
    ai_status: str
    root_cause: str
    confidence: float
    suggestions: str
    created_at: datetime
    updated_at: datetime


class ReportDetail(ReportRead):
    patterns: list[AbnormalPatternRead] = []
    task: dict[str, object] = {}
    host_results: list[TaskProgressItem] = []
    group_name: str = ""
    source_name: str = ""
    source_path: str = ""
    rule_name: str = ""
    previous_report_id: int | None = None


class LogEntryRead(ORMModel):
    id: int
    task_id: int
    host_id: int
    host_name: str = ""
    ts: datetime | None
    level: str
    source: str
    message: str
    is_parsed: bool


class ReportReparseResult(ORMModel):
    total_entries: int
    parsed_entries: int
    pattern_count: int


class ReportAskRequest(ORMModel):
    question: str = Field(min_length=1, max_length=2000)


class ReportAskResponse(ORMModel):
    answer: str


class PatternDiffItem(ORMModel):
    template: str
    level: str
    current_count: int
    previous_count: int
    delta: int
    is_burst: bool = False


class ReportDiffResponse(ORMModel):
    report_id: int
    previous_report_id: int | None
    new_patterns: list[PatternDiffItem] = []
    resolved_patterns: list[PatternDiffItem] = []
    surged_patterns: list[PatternDiffItem] = []
