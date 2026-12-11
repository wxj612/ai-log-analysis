from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.models.enums import LogLevel, RuleKind

DEFAULT_LEVEL = LogLevel.INFO.value

LEVEL_ALIASES = {
    "TRACE": LogLevel.DEBUG.value,
    "FINE": LogLevel.DEBUG.value,
    "FINEST": LogLevel.DEBUG.value,
    "DEBUG": LogLevel.DEBUG.value,
    "INFO": LogLevel.INFO.value,
    "INFORMATION": LogLevel.INFO.value,
    "NOTICE": LogLevel.INFO.value,
    "CONFIG": LogLevel.INFO.value,
    "WARN": LogLevel.WARN.value,
    "WARNING": LogLevel.WARN.value,
    "ERR": LogLevel.ERROR.value,
    "ERROR": LogLevel.ERROR.value,
    "SEVERE": LogLevel.ERROR.value,
    "CRIT": LogLevel.FATAL.value,
    "CRITICAL": LogLevel.FATAL.value,
    "FATAL": LogLevel.FATAL.value,
    "ALERT": LogLevel.FATAL.value,
    "EMERG": LogLevel.FATAL.value,
    "PANIC": LogLevel.FATAL.value,
}


from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings

ONE_DAY = timedelta(days=1)


_FIXED_TZ_OFFSETS: dict[str, timezone] = {
    "ASIA/SHANGHAI": timezone(timedelta(hours=8)),
    "ASIA/CHONGQING": timezone(timedelta(hours=8)),
    "ASIA/HONG_KONG": timezone(timedelta(hours=8)),
    "ASIA/TAIPEI": timezone(timedelta(hours=8)),
    "UTC+8": timezone(timedelta(hours=8)),
    "+08:00": timezone(timedelta(hours=8)),
}


def get_log_timezone() -> timezone | ZoneInfo:
    tz_name = (settings.log_timezone or "").strip()
    if not tz_name or tz_name.upper() == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return _FIXED_TZ_OFFSETS.get(tz_name.upper(), timezone.utc)


@dataclass
class RuleSpec:
    code: str = "custom"
    kind: str = RuleKind.SINGLE.value
    pattern: str = ""
    timestamp_format: str = ""
    level_mapping: dict[str, str] = field(default_factory=dict)
    continuation_pattern: str = ""


@dataclass
class ParsedEntry:
    ts: datetime | None = None
    level: str = DEFAULT_LEVEL
    source: str = ""
    message: str = ""
    raw_text: str = ""
    is_parsed: bool = True


def _attach_default_tz(parsed: datetime) -> datetime:
    log_tz = get_log_timezone()
    if parsed.year == 1900:
        now = datetime.now(log_tz)
        parsed = parsed.replace(year=now.year)
        candidate = parsed if parsed.tzinfo else parsed.replace(tzinfo=log_tz)
        if candidate > now + ONE_DAY:
            parsed = parsed.replace(year=now.year - 1)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=log_tz)


def parse_timestamp(value: str, fmt: str) -> datetime | None:
    cleaned = value.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    if not cleaned:
        return None
    # 纯数字（可选小数）优先按 Unix 秒时间戳解析（同时拦截超出合理范围的短数字如 "123"）
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return parse_epoch_timestamp(cleaned)
    fmt_lower = (fmt or "").strip().lower()
    if fmt_lower and fmt_lower not in {"iso", "iso8601", "epoch", "unix", "unix_timestamp", "auto"}:
        try:
            parsed = datetime.strptime(cleaned, fmt)
        except ValueError:
            return parse_timestamp_fallback(cleaned)
        return _attach_default_tz(parsed)
    return parse_timestamp_fallback(cleaned)


_FALLBACK_FORMATS = (
    "%Y-%m-%d %H:%M:%S,%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S,%f",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%d/%b/%Y:%H:%M:%S %z",
    "%b %d %H:%M:%S",
)


_EPOCH_MIN = 946684800  # 2000-01-01T00:00:00Z
_EPOCH_MAX = 4102444800  # 2100-01-01T00:00:00Z


def parse_epoch_timestamp(value: str) -> datetime | None:
    """Unix 秒时间戳（含小数毫秒，如 Squid 的 1796685324.766）。"""
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    if not (_EPOCH_MIN <= seconds < _EPOCH_MAX):
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def parse_timestamp_fallback(value: str) -> datetime | None:
    cleaned = value.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return parse_epoch_timestamp(cleaned)
    normalized = cleaned.replace(",", ".")
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
        return _attach_default_tz(parsed)
    except ValueError:
        pass
    for fmt in _FALLBACK_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
        return _attach_default_tz(parsed)
    return None


def infer_level_from_message(message: str) -> str:
    """No explicit level token (e.g. syslog): infer severity from message keywords.

    Syslog lines carry no level field, so without this every line defaulted to
    INFO and clustering (which only looks at WARN/ERROR/FATAL) always found
    nothing. Explicit level/status tokens still take precedence; this only
    runs when neither is present. Checked most severe first.
    """
    text = message or ""
    for level, pattern in _LEVEL_KEYWORDS:
        if pattern.search(text):
            return level
    return DEFAULT_LEVEL


# 关键词两侧用“非字母”做边界而非 \b：日志里常见下划线/连字符拼接的词
#（如 TCP_DENIED、ERR_CONNECTION_REFUSED），\b 会把下划线当成词内字符，
#导致 denied/refused 匹配不上，整行被误判成 INFO。
_LEVEL_KEYWORDS: list[tuple[str, re.Pattern[str]]] = [
    (LogLevel.FATAL.value, re.compile(r"(?<![A-Za-z])(?:fatal|panic|emerg(?:ency)?|critical|crit)(?![A-Za-z])", re.IGNORECASE)),
    (
        LogLevel.ERROR.value,
        re.compile(
            r"(?<![A-Za-z])(?:error|err|failed|failure|exception|refused|denied|timeout|unable to|cannot|could not|segfault|out of memory|oom-?killer)(?![A-Za-z])",
            re.IGNORECASE,
        ),
    ),
    (LogLevel.WARN.value, re.compile(r"(?<![A-Za-z])(?:warn(?:ing)?|deprecated|retry(?:ing)?|retries)(?![A-Za-z])", re.IGNORECASE)),
    (LogLevel.DEBUG.value, re.compile(r"(?<![A-Za-z])(?:debug|trace)(?![A-Za-z])", re.IGNORECASE)),
]


_VALID_LEVELS = {item.value for item in LogLevel}


def normalize_level(raw: str | None, level_mapping: dict[str, str]) -> str:
    if raw:
        key = raw.strip().upper()
        upper_mapping = {str(k).strip().upper(): str(v).strip().upper() for k, v in level_mapping.items()}
        if key in upper_mapping:
            mapped = upper_mapping[key]
            return LEVEL_ALIASES.get(mapped, mapped if mapped in _VALID_LEVELS else DEFAULT_LEVEL)
        return LEVEL_ALIASES.get(key, DEFAULT_LEVEL)
    return DEFAULT_LEVEL


def level_from_status(status: str, level_mapping: dict[str, str]) -> str:
    digits = status.strip()
    if not digits.isdigit():
        return DEFAULT_LEVEL
    prefix = digits[0]
    upper_mapping = {str(k).strip().upper(): str(v).strip().upper() for k, v in level_mapping.items()}
    if digits in upper_mapping:
        mapped = upper_mapping[digits]
        return LEVEL_ALIASES.get(mapped, mapped if mapped in _VALID_LEVELS else DEFAULT_LEVEL)
    if prefix in upper_mapping:
        mapped = upper_mapping[prefix]
        return LEVEL_ALIASES.get(mapped, mapped if mapped in _VALID_LEVELS else DEFAULT_LEVEL)
    if digits.startswith("5"):
        return LogLevel.ERROR.value
    if digits.startswith("4"):
        return LogLevel.WARN.value
    return LogLevel.INFO.value


_SQUID_TS_EXPR = (
    r"\d{4}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\[?\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4}\]?"
    r"|\d{9,11}(?:\.\d+)?"
)

SQUID_LINE_RE = re.compile(
    rf"^\s*(?P<timestamp>{_SQUID_TS_EXPR})\s+"
    r"-?\d+\s+"
    r"(?P<source>\S+)\s+"
    r"(?P<message>[A-Za-z][A-Za-z0-9_-]+/(?P<status>\d{3})\s+.*?)\s*$"
)

LEADING_TIMESTAMP_RE = re.compile(
    r"^\s*\[?(?P<timestamp>"
    r"\d{4}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4}"
    r"|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}"
    r"|\d{10}(?:\.\d+)?"
    r")\]?(?:\s+|$)"
)


def extract_leading_timestamp(line: str) -> datetime | None:
    m = LEADING_TIMESTAMP_RE.match(line or "")
    if m is None:
        return None
    return parse_timestamp(m.group("timestamp"), "auto")


def fallback_parse_line(line: str, level_mapping: dict[str, str] | None = None) -> ParsedEntry:
    mapping = level_mapping or {}
    squid_match = SQUID_LINE_RE.match(line)
    if squid_match is not None:
        groups = squid_match.groupdict()
        ts = parse_timestamp(groups.get("timestamp") or "", "auto")
        status = groups.get("status") or ""
        return ParsedEntry(
            ts=ts,
            level=level_from_status(status, mapping),
            source=(groups.get("source") or "").strip(),
            message=(groups.get("message") or line).strip(),
            raw_text=line,
            is_parsed=True,
        )
    return ParsedEntry(
        ts=extract_leading_timestamp(line),
        level=infer_level_from_message(line),
        message=line,
        raw_text=line,
        is_parsed=False,
    )


class LogParser:
    def __init__(self, spec: RuleSpec) -> None:
        self.spec = spec
        self._regex = re.compile(spec.pattern)
        self._continuation = (
            re.compile(spec.continuation_pattern) if spec.continuation_pattern else None
        )

    def parse(self, text: str) -> list[ParsedEntry]:
        entries: list[ParsedEntry] = []
        if self.spec.kind == RuleKind.MULTILINE.value:
            self._parse_multiline(text, entries)
        else:
            self._parse_single(text, entries)
        return entries

    def _parse_single(self, text: str, entries: list[ParsedEntry]) -> None:
        for line in text.splitlines():
            if not line.strip():
                continue
            entries.append(self._build_entry(line))

    def _parse_multiline(self, text: str, entries: list[ParsedEntry]) -> None:
        current: ParsedEntry | None = None
        for line in text.splitlines():
            if not line.strip():
                continue
            match = self._regex.match(line)
            if match is not None:
                current = self._build_entry(line, match)
                entries.append(current)
                continue
            if current is not None and (
                self._continuation is None or self._continuation.match(line)
            ):
                current.message = f"{current.message}\n{line}" if current.message else line
                current.raw_text = f"{current.raw_text}\n{line}"
                continue
            current = None
            entries.append(fallback_parse_line(line, self.spec.level_mapping))

    def _build_entry(self, line: str, match: re.Match[str] | None = None) -> ParsedEntry:
        if match is None:
            match = self._regex.match(line)
        if match is None:
            return fallback_parse_line(line, self.spec.level_mapping)
        groups = match.groupdict()
        message = (groups.get("message") or groups.get("request") or line).strip()
        status = groups.get("status")
        level_field = groups.get("level")
        if level_field:
            level = normalize_level(level_field, self.spec.level_mapping)
        elif status:
            level = level_from_status(status, self.spec.level_mapping)
        else:
            level = infer_level_from_message(message)
        ts = parse_timestamp(groups.get("timestamp") or "", self.spec.timestamp_format)
        if ts is None:
            ts = extract_leading_timestamp(line)
        return ParsedEntry(
            ts=ts,
            level=level,
            source=(groups.get("source") or "").strip(),
            message=message,
            raw_text=line,
            is_parsed=True,
        )
