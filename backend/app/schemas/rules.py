from __future__ import annotations

import re
from datetime import datetime

from pydantic import Field, field_validator

from app.models.enums import RuleKind
from app.schemas.base import ORMModel


def _validate_regex(expr: str, label: str) -> str:
    if not expr:
        return expr
    try:
        re.compile(expr)
    except re.error as exc:
        raise ValueError(f"{label} 正则表达式语法无效: {exc}") from exc
    return expr


class ParsingRuleCreate(ORMModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    kind: str = RuleKind.SINGLE.value
    pattern: str = Field(min_length=1)
    timestamp_format: str = ""
    level_mapping: dict[str, str] = Field(default_factory=dict)
    continuation_pattern: str = ""

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        if value not in {item.value for item in RuleKind}:
            raise ValueError("kind 必须为 single 或 multiline")
        return value

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, value: str) -> str:
        return _validate_regex(value, "主匹配")

    @field_validator("continuation_pattern")
    @classmethod
    def _check_continuation(cls, value: str) -> str:
        return _validate_regex(value, "续行匹配")


class ParsingRuleUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    kind: str | None = None
    pattern: str | None = None
    timestamp_format: str | None = None
    level_mapping: dict[str, str] | None = None
    continuation_pattern: str | None = None

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str | None) -> str | None:
        if value is not None and value not in {item.value for item in RuleKind}:
            raise ValueError("kind 必须为 single 或 multiline")
        return value

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, value: str | None) -> str | None:
        if value is not None:
            if not value.strip():
                raise ValueError("主匹配正则表达式不能为空")
            return _validate_regex(value, "主匹配")
        return value

    @field_validator("continuation_pattern")
    @classmethod
    def _check_continuation(cls, value: str | None) -> str | None:
        if value is not None:
            return _validate_regex(value, "续行匹配")
        return value


class ParsingRuleRead(ORMModel):
    id: int
    code: str
    name: str
    kind: str
    pattern: str
    timestamp_format: str
    level_mapping: str
    continuation_pattern: str
    is_builtin: bool


class ParsingRuleTestRequest(ORMModel):
    kind: str = RuleKind.SINGLE.value
    pattern: str = Field(min_length=1)
    timestamp_format: str = ""
    level_mapping: dict[str, str] = Field(default_factory=dict)
    continuation_pattern: str = ""
    sample_text: str = Field(min_length=1, max_length=100000)

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, value: str) -> str:
        return _validate_regex(value, "主匹配")

    @field_validator("continuation_pattern")
    @classmethod
    def _check_continuation(cls, value: str) -> str:
        return _validate_regex(value, "续行匹配")


class ParsedPreviewItem(ORMModel):
    ts: datetime | None
    level: str
    source: str
    message: str
    raw_text: str
    is_parsed: bool


class ParsingRuleTestResponse(ORMModel):
    total_entries: int
    parsed_entries: int
    entries: list[ParsedPreviewItem]


class LogSourceCreate(ORMModel):
    group_id: int
    rule_id: int
    name: str = Field(min_length=1, max_length=128)
    path: str = Field(min_length=1, max_length=1024)
    scope_lines: int = Field(default=2000, ge=1, le=200000)
    scope_minutes: int = Field(default=0, ge=0, le=10080)


class LogSourceUpdate(ORMModel):
    group_id: int | None = None
    rule_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    path: str | None = Field(default=None, min_length=1, max_length=1024)
    scope_lines: int | None = Field(default=None, ge=1, le=200000)
    scope_minutes: int | None = Field(default=None, ge=0, le=10080)


class LogSourceRead(ORMModel):
    id: int
    group_id: int
    rule_id: int
    name: str
    path: str
    scope_lines: int
    scope_minutes: int
