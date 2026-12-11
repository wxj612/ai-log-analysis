from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_session
from app.models.assets import Host, HostGroup, LogSource, User
from app.models.enums import AiStatus, TaskStatus
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask, LogEntry, TaskHostResult
from app.schemas.reports import (
    AbnormalPatternRead,
    LogEntryRead,
    PatternDiffItem,
    ReportAskRequest,
    ReportAskResponse,
    ReportDetail,
    ReportDiffResponse,
    ReportListItem,
    ReportRead,
    ReportReparseResult,
)
from app.schemas.tasks import TaskProgressItem
from app.services.ai import AiAnalysisError, AiAnalysisService, PatternBrief
from app.services.llm_settings import load_llm_config
from app.services.orchestrator import TaskStateError, build_desensitize_terms, get_orchestrator

router = APIRouter(prefix="/reports", tags=["reports"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _load_report_context(session: AsyncSession, report: AnalysisReport) -> tuple[CollectionTask | None, LogSource | None, HostGroup | None]:
    task = await session.get(CollectionTask, report.task_id)
    source = await session.get(LogSource, task.source_id) if task is not None else None
    group = await session.get(HostGroup, source.group_id) if source is not None else None
    return task, source, group


@router.get("", response_model=list[ReportListItem])
async def list_reports(
    group_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[ReportListItem]:
    stmt = (
        select(AnalysisReport, CollectionTask.status, HostGroup.name, LogSource.name)
        .join(CollectionTask, CollectionTask.id == AnalysisReport.task_id)
        .join(LogSource, LogSource.id == CollectionTask.source_id)
        .outerjoin(HostGroup, HostGroup.id == LogSource.group_id)
        .order_by(AnalysisReport.id.desc())
        .limit(limit)
    )
    if group_id is not None:
        stmt = stmt.where(LogSource.group_id == group_id)
    rows = (await session.execute(stmt)).all()
    task_ids = [report.task_id for report, _, _, _ in rows]
    counts: dict[int, int] = {}
    if task_ids:
        counts = dict(
            (
                await session.execute(
                    select(AbnormalPattern.task_id, func.count(AbnormalPattern.id))
                    .where(AbnormalPattern.task_id.in_(task_ids))
                    .group_by(AbnormalPattern.task_id)
                )
            ).all()
        )
    items: list[ReportListItem] = []
    for report, task_status, group_name, source_name in rows:
        items.append(
            ReportListItem(
                id=report.id,
                task_id=report.task_id,
                ai_status=report.ai_status,
                created_at=report.created_at,
                task_status=task_status,
                group_name=group_name or "",
                source_name=source_name or "",
                pattern_count=counts.get(report.task_id, 0),
            )
        )
    return items


@router.get("/{report_id}", response_model=ReportDetail)
async def get_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> ReportDetail:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    patterns = list(
        await session.scalars(
            select(AbnormalPattern).where(AbnormalPattern.task_id == report.task_id).order_by(AbnormalPattern.count.desc())
        )
    )
    task, source, group = await _load_report_context(session, report)
    host_rows = (
        await session.execute(
            select(TaskHostResult, Host.name)
            .outerjoin(Host, Host.id == TaskHostResult.host_id)
            .where(TaskHostResult.task_id == report.task_id)
            .order_by(TaskHostResult.host_id)
        )
    ).all()
    host_results = [
        TaskProgressItem(
            host_id=res.host_id,
            host_name=host_name or f"host-{res.host_id}",
            status=res.status,
            line_count=res.line_count,
            duration_ms=res.duration_ms,
            error_message=res.error_message[:500],
        )
        for res, host_name in host_rows
    ]
    previous_report_id: int | None = None
    if task is not None:
        previous_report_id = await session.scalar(
            select(AnalysisReport.id)
            .join(CollectionTask, CollectionTask.id == AnalysisReport.task_id)
            .where(CollectionTask.source_id == task.source_id, AnalysisReport.id < report.id)
            .order_by(AnalysisReport.id.desc())
            .limit(1)
        )
    from app.models.assets import ParsingRule

    rule_name = ""
    if source is not None:
        rule = await session.get(ParsingRule, source.rule_id)
        if rule is not None:
            rule_name = rule.name
    return ReportDetail(
        id=report.id,
        task_id=report.task_id,
        ai_status=report.ai_status,
        root_cause=report.root_cause,
        confidence=report.confidence,
        suggestions=report.suggestions,
        created_at=report.created_at,
        updated_at=report.updated_at,
        patterns=[AbnormalPatternRead.model_validate(p) for p in patterns],
        task=(
            {}
            if task is None
            else {
                "status": task.status,
                "total_hosts": task.total_hosts,
                "source_id": task.source_id,
                "error_message": task.error_message,
                "scope_lines": task.scope_lines,
                "scope_minutes": task.scope_minutes,
            }
        ),
        host_results=host_results,
        group_name=group.name if group else "",
        source_name=source.name if source else "",
        source_path=source.path if source else "",
        rule_name=rule_name,
        previous_report_id=previous_report_id,
    )


@router.get("/{report_id}/log-entries", response_model=list[LogEntryRead])
async def search_log_entries(
    report_id: int,
    keyword: str = Query(default=""),
    level: str = Query(default=""),
    host_id: int | None = Query(default=None),
    is_parsed: bool | None = Query(default=None),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=2000, ge=1, le=5000),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[LogEntryRead]:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    stmt = (
        select(LogEntry, Host.name)
        .outerjoin(Host, Host.id == LogEntry.host_id)
        .where(LogEntry.task_id == report.task_id)
    )
    if keyword:
        escaped = _escape_like(keyword.strip())
        stmt = stmt.where(LogEntry.message.ilike(f"%{escaped}%", escape="\\"))
    if level:
        stmt = stmt.where(LogEntry.level == level.upper())
    if host_id is not None:
        stmt = stmt.where(LogEntry.host_id == host_id)
    if is_parsed is not None:
        stmt = stmt.where(LogEntry.is_parsed == is_parsed)
    if order == "asc":
        ordered_stmt = stmt.order_by(LogEntry.ts.asc().nulls_last(), LogEntry.id.asc())
    else:
        # 默认最新数据排第一页：优先按日志时间戳倒序，同秒/无时间戳按采集行号倒序（文件末尾最新行在前）
        ordered_stmt = stmt.order_by(LogEntry.ts.desc().nulls_last(), LogEntry.id.desc())
    rows = (await session.execute(ordered_stmt.limit(limit))).all()
    return [
        LogEntryRead(
            id=entry.id,
            task_id=entry.task_id,
            host_id=entry.host_id,
            host_name=host_name or f"host-{entry.host_id}",
            ts=entry.ts,
            level=entry.level,
            source=entry.source,
            message=entry.message,
            is_parsed=entry.is_parsed,
        )
        for entry, host_name in rows
    ]


@router.get("/{report_id}/export")
async def export_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> Response:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    task, source, group = await _load_report_context(session, report)
    patterns = list(
        await session.scalars(
            select(AbnormalPattern).where(AbnormalPattern.task_id == report.task_id).order_by(AbnormalPattern.count.desc())
        )
    )
    lines = [
        f"# 日志分析报告 #{report.id}",
        "",
        f"- 主机组: {group.name if group else '-'}",
        f"- 日志源: {source.name if source else '-'} (`{source.path if source else '-'}`)",
        f"- AI 状态: {report.ai_status}",
        f"- 置信度: {round((report.confidence or 0.0) * 100)}%",
        "",
        "## 根因推断",
        report.root_cause or "（无）",
        "",
        "## 处置建议",
    ]
    try:
        for item in json.loads(report.suggestions or "[]"):
            lines.append(f"- {item}")
    except (TypeError, ValueError):
        pass
    lines.extend(["", "## 异常模式", ""])
    for index, pattern in enumerate(patterns, start=1):
        lines.append(
            f"{index}. [{pattern.level}] 次数={pattern.count} 主机数={pattern.host_count} 突增={pattern.is_burst}"
        )
        lines.append(f"   `{pattern.template}`")
    content = "\n".join(lines)
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="report-{report_id}.md"'},
    )


@router.post("/{report_id}/ai-analysis", response_model=ReportRead)
async def rerun_ai_analysis(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> AnalysisReport:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    task, source, group = await _load_report_context(session, report)
    patterns = list(
        await session.scalars(
            select(AbnormalPattern)
            .where(AbnormalPattern.task_id == report.task_id)
            .order_by(AbnormalPattern.count.desc())
            .limit(settings.llm_top_patterns)
        )
    )
    if not patterns:
        report.ai_status = AiStatus.SKIPPED.value
        report.root_cause = "本次采集未检出 WARN / ERROR / FATAL 级别异常日志。"
        report.confidence = 1.0
        report.suggestions = "[]"
        await session.commit()
        return report
    briefs = [
        PatternBrief(
            template=p.template,
            level=p.level,
            count=p.count,
            host_count=p.host_count,
            first_seen=str(p.first_seen or ""),
            last_seen=str(p.last_seen or ""),
            is_burst=p.is_burst,
            samples=json.loads(p.samples or "[]"),
        )
        for p in patterns
    ]
    terms = await build_desensitize_terms(session, source.group_id) if source is not None else {}
    llm_config = await load_llm_config(session)
    service = AiAnalysisService(config=llm_config)
    try:
        result = await asyncio.wait_for(
            service.analyze(
                briefs,
                group_name=group.name if group else "",
                path=source.path if source else "",
                desensitize_terms=terms,
            ),
            timeout=float(llm_config.timeout_seconds),
        )
    except Exception:  # noqa: BLE001
        report.ai_status = AiStatus.FAILED.value
        await session.commit()
        return report
    report.ai_status = AiStatus.SUCCESS.value
    report.root_cause = result.root_cause[:8000]
    report.confidence = result.confidence
    report.suggestions = json.dumps(result.suggestions, ensure_ascii=False)[:8000]
    report.raw_response = result.raw_response[:8000]
    if task is not None and task.status == TaskStatus.PARTIAL_DONE.value:
        task.status = TaskStatus.DONE.value
    await session.commit()
    return report


@router.post("/{report_id}/reparse", response_model=ReportReparseResult)
async def reparse_report_logs(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> ReportReparseResult:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    orchestrator = get_orchestrator()
    try:
        stats = await orchestrator.reparse_task(report.task_id)
    except TaskStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ReportReparseResult(**stats)


@router.post("/{report_id}/ask", response_model=ReportAskResponse)
async def ask_report_ai(
    report_id: int,
    payload: ReportAskRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> ReportAskResponse:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    _, source, group = await _load_report_context(session, report)
    patterns = list(
        await session.scalars(
            select(AbnormalPattern)
            .where(AbnormalPattern.task_id == report.task_id)
            .order_by(AbnormalPattern.count.desc())
            .limit(settings.llm_top_patterns)
        )
    )
    briefs = [
        PatternBrief(
            template=p.template,
            level=p.level,
            count=p.count,
            host_count=p.host_count,
            first_seen=str(p.first_seen or ""),
            last_seen=str(p.last_seen or ""),
            is_burst=p.is_burst,
            samples=json.loads(p.samples or "[]"),
        )
        for p in patterns
    ]
    try:
        suggestions = json.loads(report.suggestions or "[]")
        if not isinstance(suggestions, list):
            suggestions = []
    except (TypeError, ValueError):
        suggestions = []
    terms = await build_desensitize_terms(session, source.group_id) if source is not None else {}
    llm_config = await load_llm_config(session)
    service = AiAnalysisService(config=llm_config)
    try:
        answer = await asyncio.wait_for(
            service.ask(
                payload.question,
                patterns=briefs,
                root_cause=report.root_cause,
                suggestions=[str(s) for s in suggestions],
                group_name=group.name if group else "",
                path=source.path if source else "",
                desensitize_terms=terms,
            ),
            timeout=float(llm_config.timeout_seconds),
        )
    except AiAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="AI 响应超时，请稍后重试") from exc
    return ReportAskResponse(answer=answer)


@router.get("/{report_id}/diff", response_model=ReportDiffResponse)
async def diff_with_previous_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> ReportDiffResponse:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    task = await session.get(CollectionTask, report.task_id)
    if task is None:
        return ReportDiffResponse(report_id=report.id, previous_report_id=None)
    previous = await session.scalar(
        select(AnalysisReport)
        .join(CollectionTask, CollectionTask.id == AnalysisReport.task_id)
        .where(CollectionTask.source_id == task.source_id, AnalysisReport.id < report.id)
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    )
    current_patterns = list(
        await session.scalars(
            select(AbnormalPattern).where(AbnormalPattern.task_id == report.task_id).order_by(AbnormalPattern.count.desc())
        )
    )
    if previous is None:
        return ReportDiffResponse(
            report_id=report.id,
            previous_report_id=None,
            new_patterns=[
                PatternDiffItem(
                    template=p.template,
                    level=p.level,
                    current_count=p.count,
                    previous_count=0,
                    delta=p.count,
                    is_burst=p.is_burst,
                )
                for p in current_patterns
            ],
        )
    prev_patterns = list(
        await session.scalars(select(AbnormalPattern).where(AbnormalPattern.task_id == previous.task_id))
    )
    curr_map = {p.template: p for p in current_patterns}
    prev_map = {p.template: p for p in prev_patterns}
    new_items = [
        PatternDiffItem(
            template=p.template,
            level=p.level,
            current_count=p.count,
            previous_count=0,
            delta=p.count,
            is_burst=p.is_burst,
        )
        for tpl, p in curr_map.items()
        if tpl not in prev_map
    ]
    resolved_items = [
        PatternDiffItem(
            template=p.template,
            level=p.level,
            current_count=0,
            previous_count=p.count,
            delta=-p.count,
            is_burst=False,
        )
        for tpl, p in prev_map.items()
        if tpl not in curr_map
    ]
    surged_items = [
        PatternDiffItem(
            template=p.template,
            level=p.level,
            current_count=p.count,
            previous_count=prev_map[tpl].count,
            delta=p.count - prev_map[tpl].count,
            is_burst=p.is_burst,
        )
        for tpl, p in curr_map.items()
        if tpl in prev_map and (p.count > prev_map[tpl].count or p.is_burst)
    ]
    surged_items.sort(key=lambda x: x.delta, reverse=True)
    return ReportDiffResponse(
        report_id=report.id,
        previous_report_id=previous.id,
        new_patterns=new_items,
        resolved_patterns=resolved_items,
        surged_patterns=surged_items,
    )
