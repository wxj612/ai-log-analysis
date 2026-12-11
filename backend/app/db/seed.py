from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assets import ParsingRule
from app.models.enums import RuleKind

BUILTIN_RULES: list[dict[str, str]] = [
    {
        "code": "syslog",
        "name": "Syslog 标准格式",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}|"
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?))\s+"
        r"(?:(?P<hostname>\S+)\s+)?(?P<source>[\w\-\./]+)(?:\[(?P<pid>\d+)\])?:\s+"
        r"(?P<message>.*)$",
        "timestamp_format": "%b %d %H:%M:%S",
        # Timestamp accepts classic syslog ("Dec  7 10:00:01") or ISO8601
        # ("2026-10-26T20:30:01.666738+08:00"). timestamp_format stays classic;
        # parse_timestamp falls back to fromisoformat for ISO values.
        # Syslog carries no level token: parser infers severity from message
        # keywords (error/failed -> ERROR, warning -> WARN, ...), else INFO.
        "level_mapping": "{}",
        "continuation_pattern": "",
    },
    {
        "code": "nginx_access",
        "name": "Nginx 访问日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<remote>\S+)\s+\S+\s+\S+\s+\[(?P<timestamp>[^\]]+)\]\s+"
        r'"(?P<request>[^"]*)"\s+(?P<status>\d{3})\s+(?P<size>\d+)',
        "timestamp_format": "%d/%b/%Y:%H:%M:%S %z",
        "level_mapping": '{"5": "ERROR", "4": "WARN"}',
        "continuation_pattern": "",
    },
    {
        "code": "nginx_error",
        "name": "Nginx 错误日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})\s+"
        r"\[(?P<level>\w+)\]\s+(?P<pid>\d+)#(?P<tid>\d+):\s+(?P<message>.*)$",
        "timestamp_format": "%Y/%m/%d %H:%M:%S",
        "level_mapping": '{"error": "ERROR", "crit": "FATAL", "alert": "FATAL", "emerg": "FATAL",'
        ' "warn": "WARN", "notice": "INFO", "info": "INFO", "debug": "DEBUG"}',
        "continuation_pattern": "",
    },
    {
        "code": "logback_java",
        "name": "Java Logback / Log4j 应用日志",
        "kind": RuleKind.MULTILINE.value,
        "pattern": r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[.,]\d{3})\s+"
        r"(?:\[(?P<thread>[^\]]+)\]\s+)?(?P<level>[A-Z]+)\s+(?P<source>[\w\.\$\-]+)\s+-\s+"
        r"(?P<message>.*)$",
        "timestamp_format": "%Y-%m-%d %H:%M:%S,%f",
        "level_mapping": '{"WARNING": "WARN", "SEVERE": "ERROR", "FINE": "DEBUG", "CONFIG": "INFO"}',
        "continuation_pattern": r"^(?:Caused by:|Suppressed:|\s+(?:at|\.\.\.|\d+\s+more)|\s{2,}\S)",
    },
    {
        "code": "squid_access",
        "name": "Squid 访问日志",
        "kind": RuleKind.SINGLE.value,
        # 兼容 Squid 原生 epoch 时间戳（1796685324.766）、可读本地/ISO 时间戳
        #（2026-12-10 18:24:32.711 / 2026-12-10T18:24:32.711+08:00）以及 CLF 时间戳
        #（[10/Dec/2026:18:24:32 +0800]）；提取客户端 IP 为 source，动作/状态码起的正文为 message。
        "pattern": (
            r"^\s*(?P<timestamp>"
            r"\d{4}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
            r"|\[?\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4}\]?"
            r"|\d+(?:\.\d+)?"
            r")\s+\S+\s+(?P<source>\S+)\s+(?P<message>\S+/(?P<status>\d{3})\s+.*?)\s*$"
        ),
        "timestamp_format": "auto",
        "level_mapping": '{"5": "ERROR", "4": "WARN"}',
        "continuation_pattern": "",
    },
    {
        "code": "generic_iso8601",
        "name": "通用 ISO8601 日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"
        r"(?:Z|[+-]\d{2}:?\d{2})?)\s+\[(?P<level>[A-Z]+)\]\s+"
        r"(?:(?P<source>[\w\.\-\$]+)\s*)?-?\s*(?P<message>.*)$",
        "timestamp_format": "iso",
        "level_mapping": "{}",
        "continuation_pattern": "",
    },
]


async def seed_parsing_rules(session: AsyncSession) -> None:
    existing_rows = {row.code: row for row in await session.scalars(select(ParsingRule))}
    for rule in BUILTIN_RULES:
        current = existing_rows.get(rule["code"])
        if current is None:
            session.add(ParsingRule(is_builtin=True, **rule))
            continue
        # 对内置 squid_access 规则在每次启动时兜底同步最新正则与时间格式（防止未执行迁移时仍是旧 epoch 规则）
        if current.is_builtin and rule["code"] == "squid_access":
            if current.pattern != rule["pattern"] or current.timestamp_format != rule["timestamp_format"]:
                current.pattern = rule["pattern"]
                current.timestamp_format = rule["timestamp_format"]
    await session.commit()


async def repair_unparsed_log_entries(session: AsyncSession) -> int:
    """启动时自动修复历史入库但缺失时间戳（ts IS NULL）的 Squid / 带前置时间戳日志行。"""
    from app.models.tasks import LogEntry
    from app.services.parser import fallback_parse_line

    rows = list(await session.scalars(select(LogEntry).where(LogEntry.ts.is_(None)).limit(50000)))
    repaired = 0
    for row in rows:
        raw = row.raw_text or row.message
        if not raw:
            continue
        parsed = fallback_parse_line(raw)
        if parsed.ts is not None:
            row.ts = parsed.ts
            if parsed.is_parsed:
                row.is_parsed = True
                row.level = parsed.level
                row.source = parsed.source
                row.message = parsed.message[:20000]
            repaired += 1
    if repaired:
        await session.commit()
    return repaired
