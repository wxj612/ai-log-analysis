from __future__ import annotations

import asyncio
import json
import logging
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.crypto import get_cipher
from app.db.session import get_session_factory
from app.models.assets import Host, HostGroup, LogSource, ParsingRule
from app.models.enums import (
    ABNORMAL_LEVELS,
    AiStatus,
    HostResultStatus,
    HostStatus,
    TaskStatus,
    TriggerType,
)
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask, LogEntry, TaskHostResult
from app.schemas.tasks import TaskProgressItem
from app.services.ai import AiAnalysisService, PatternBrief
from app.services.cluster import ClusterInput, LogCluster, PatternResult, detect_burst
from app.services.llm_settings import load_llm_config
from app.services.notifier import check_and_alert
from app.services.parser import LogParser, RuleSpec
from app.services.ssh_collector import HostTarget, collect_host_logs

logger = logging.getLogger(__name__)

ENTRY_BATCH = 500
MAX_PROGRESS_CACHE = 200


@dataclass
class BatchResult:
    host_id: int
    status: str
    line_count: int
    duration_ms: int
    error_message: str = ""


class TaskStateError(Exception):
    pass


async def build_desensitize_terms(session: AsyncSession, group_id: int) -> dict[str, str]:
    hosts = list(await session.scalars(select(Host).where(Host.group_id == group_id)))
    terms: dict[str, str] = {}
    for index, host in enumerate(hosts, start=1):
        if host.address:
            terms[host.address] = f"HOST_{index}"
        if host.username:
            terms[host.username] = f"USER_{index}"
    return terms


class Orchestrator:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_ssh)
        self._progress: OrderedDict[int, list[TaskProgressItem]] = OrderedDict()
        self._running: set[int] = set()

    def get_progress(self, task_id: int) -> list[TaskProgressItem]:
        return self._progress.get(task_id, [])

    async def load_progress(self, task_id: int) -> list[TaskProgressItem]:
        if task_id in self._progress:
            return self._progress[task_id]
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(TaskHostResult, Host.name)
                    .outerjoin(Host, Host.id == TaskHostResult.host_id)
                    .where(TaskHostResult.task_id == task_id)
                    .order_by(TaskHostResult.host_id)
                )
            ).all()
        return [
            TaskProgressItem(
                host_id=res.host_id,
                host_name=host_name or f"host-{res.host_id}",
                status=res.status,
                line_count=res.line_count,
                duration_ms=res.duration_ms,
                error_message=res.error_message[:500],
            )
            for res, host_name in rows
        ]

    def _cache_progress(self, task_id: int, items: list[TaskProgressItem]) -> None:
        self._progress[task_id] = items
        self._progress.move_to_end(task_id)
        while len(self._progress) > MAX_PROGRESS_CACHE:
            oldest_key = next((k for k in self._progress if k not in self._running), None)
            if oldest_key is None:
                break
            self._progress.pop(oldest_key, None)

    def is_running(self, task_id: int) -> bool:
        return task_id in self._running

    async def create_task(
        self,
        source_id: int,
        host_ids: list[int],
        trigger_type: str = TriggerType.MANUAL.value,
        scope_lines: int | None = None,
        scope_minutes: int | None = None,
    ) -> int:
        async with self._session_factory() as session:
            source = await session.get(LogSource, source_id)
            if source is None:
                raise ValueError("日志源不存在")
            stmt = select(Host).where(Host.group_id == source.group_id)
            if host_ids:
                stmt = stmt.where(Host.id.in_(host_ids))
            hosts = list(await session.scalars(stmt))
            task = CollectionTask(
                source_id=source_id,
                trigger_type=trigger_type,
                status=TaskStatus.PENDING.value,
                total_hosts=len(hosts),
                scope_lines=scope_lines or source.scope_lines,
                scope_minutes=scope_minutes if scope_minutes is not None else source.scope_minutes,
            )
            session.add(task)
            await session.flush()
            for host in hosts:
                session.add(TaskHostResult(task_id=task.id, host_id=host.id, status=HostResultStatus.PENDING.value))
            # 提前创建关联报告记录，使任务进行中及失败时也能在报告列表实时追踪
            session.add(AnalysisReport(task_id=task.id, ai_status=AiStatus.PENDING.value))
            await session.commit()
            self._cache_progress(
                task.id,
                [
                    TaskProgressItem(
                        host_id=host.id,
                        host_name=host.name,
                        status=HostResultStatus.PENDING.value,
                        line_count=0,
                        duration_ms=0,
                        error_message="",
                    )
                    for host in hosts
                ],
            )
            return task.id

    async def run_task(self, task_id: int) -> None:
        if task_id in self._running:
            return
        self._running.add(task_id)
        try:
            await self._execute(task_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("任务 %s 执行失败", task_id)
            await self._mark_failed(task_id, str(exc))
        finally:
            self._running.discard(task_id)

    async def _mark_failed(self, task_id: int, message: str) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = TaskStatus.FAILED.value
                task.error_message = message[:2000]
                task.finished_at = datetime.now(timezone.utc)
            report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))
            if report is not None and report.ai_status in {AiStatus.PENDING.value, AiStatus.RUNNING.value}:
                report.ai_status = AiStatus.FAILED.value
                if not report.root_cause:
                    report.root_cause = f"任务执行异常：{message[:500]}"
            await session.commit()

    async def _execute(self, task_id: int, only_failed: bool = False) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is None:
                return
            source = await session.get(LogSource, task.source_id)
            if source is None:
                await self._finish_with_status(task_id, TaskStatus.FAILED.value, "日志源不存在")
                return
            rule = await session.get(ParsingRule, source.rule_id)
            if rule is None:
                await self._finish_with_status(task_id, TaskStatus.FAILED.value, "解析规则不存在")
                return
            host_stmt = select(TaskHostResult).where(TaskHostResult.task_id == task_id).order_by(TaskHostResult.host_id)
            all_host_rows = list(await session.scalars(host_stmt))
            if only_failed:
                target_rows = [r for r in all_host_rows if r.status != HostResultStatus.SUCCESS.value]
                for r in target_rows:
                    r.status = HostResultStatus.PENDING.value
                    r.error_message = ""
                if target_rows:
                    await session.execute(
                        delete(LogEntry).where(
                            LogEntry.task_id == task_id,
                            LogEntry.host_id.in_([r.host_id for r in target_rows]),
                        )
                    )
            else:
                target_rows = all_host_rows
            host_ids = [row.host_id for row in target_rows]
            task.status = TaskStatus.COLLECTING.value
            task.error_message = ""
            task.started_at = datetime.now(timezone.utc)
            task.finished_at = None
            await session.commit()
            spec = RuleSpec(
                code=rule.code,
                kind=rule.kind,
                pattern=rule.pattern,
                timestamp_format=rule.timestamp_format,
                level_mapping=json.loads(rule.level_mapping or "{}"),
                continuation_pattern=rule.continuation_pattern,
            )
            path = source.path
            scope_lines = task.scope_lines
            scope_minutes = task.scope_minutes
            group_id = source.group_id
            group = await session.get(HostGroup, group_id)
            group_name = group.name if group else ""
        if not all_host_rows:
            await self._skip_report(task_id, "该主机组下暂无主机")
            await self._finish_with_status(task_id, TaskStatus.FAILED.value, "该主机组下暂无主机")
            return
        parser = LogParser(spec)
        for batch_start in range(0, len(host_ids), settings.batch_size):
            batch = host_ids[batch_start : batch_start + settings.batch_size]
            await asyncio.gather(
                *(self._process_host(task_id, host_id, path, scope_lines, scope_minutes, parser) for host_id in batch)
            )
        async with self._session_factory() as session:
            final_rows = list(
                await session.scalars(select(TaskHostResult).where(TaskHostResult.task_id == task_id))
            )
        success_count = sum(1 for r in final_rows if r.status == HostResultStatus.SUCCESS.value)
        await self._set_status(task_id, TaskStatus.PARSING.value)
        if success_count == 0:
            errors = [f"主机#{r.host_id}: {r.error_message}" for r in final_rows if r.error_message]
            summary = "；".join(errors[:3]) if errors else "全部主机采集失败"
            await self._skip_report(task_id, f"全部主机采集失败（{summary}）")
            await self._finish_with_status(task_id, TaskStatus.FAILED.value, summary or "全部主机采集失败")
            return
        await self._set_status(task_id, TaskStatus.CLUSTERING.value)
        pattern_results = await self._cluster_and_save(task_id)
        await self._set_status(task_id, TaskStatus.ANALYZING.value)
        ai_ok = await self._analyze_and_save(task_id, pattern_results, group_name, path, group_id)
        await self._finish_with_status(task_id, TaskStatus.DONE.value if ai_ok else TaskStatus.PARTIAL_DONE.value)
        try:
            await check_and_alert(self._session_factory, task_id)
        except Exception:  # noqa: BLE001
            logger.exception("任务 %s 的告警推送执行异常", task_id)

    async def retry_failed_hosts(self, task_id: int) -> None:
        if task_id in self._running:
            raise TaskStateError("任务正在执行中")
        self._running.add(task_id)
        try:
            await self._execute(task_id, only_failed=True)
        except Exception as exc:  # noqa: BLE001
            logger.exception("任务 %s 失败主机重试失败", task_id)
            await self._mark_failed(task_id, str(exc))
        finally:
            self._running.discard(task_id)

    async def reparse_task(self, task_id: int) -> dict[str, int]:
        """使用日志源当前绑定的解析规则，对任务已入库的原始日志重新解析并重新聚类。"""
        if task_id in self._running:
            raise TaskStateError("任务正在执行中，无法重新解析")
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is None:
                raise ValueError("任务不存在")
            source = await session.get(LogSource, task.source_id)
            if source is None:
                raise ValueError("日志源不存在")
            rule = await session.get(ParsingRule, source.rule_id)
            if rule is None:
                raise ValueError("解析规则不存在")
            spec = RuleSpec(
                code=rule.code,
                kind=rule.kind,
                pattern=rule.pattern,
                timestamp_format=rule.timestamp_format,
                level_mapping=json.loads(rule.level_mapping or "{}"),
                continuation_pattern=rule.continuation_pattern,
            )
            parser = LogParser(spec)
            existing = list(
                await session.scalars(
                    select(LogEntry).where(LogEntry.task_id == task_id).order_by(LogEntry.host_id, LogEntry.id)
                )
            )
            by_host: dict[int, list[str]] = {}
            for entry in existing:
                raw = entry.raw_text or entry.message
                if raw:
                    by_host.setdefault(entry.host_id, []).append(raw)
            await session.execute(delete(LogEntry).where(LogEntry.task_id == task_id))
            total_entries = 0
            parsed_entries = 0
            for host_id, lines in by_host.items():
                parsed = parser.parse("\n".join(lines))
                total_entries += len(parsed)
                parsed_entries += sum(1 for item in parsed if item.is_parsed)
                for start in range(0, len(parsed), ENTRY_BATCH):
                    session.add_all(
                        [
                            LogEntry(
                                task_id=task_id,
                                host_id=host_id,
                                ts=e.ts,
                                level=e.level,
                                source=e.source,
                                message=e.message[:20000],
                                raw_text=e.raw_text[:20000],
                                is_parsed=e.is_parsed,
                            )
                            for e in parsed[start : start + ENTRY_BATCH]
                        ]
                    )
            await session.commit()
        patterns = await self._cluster_and_save(task_id)
        return {
            "total_entries": total_entries,
            "parsed_entries": parsed_entries,
            "pattern_count": len(patterns),
        }

    async def _skip_report(self, task_id: int, reason: str) -> None:
        async with self._session_factory() as session:
            report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))
            if report is None:
                report = AnalysisReport(task_id=task_id)
                session.add(report)
            report.ai_status = AiStatus.SKIPPED.value
            report.root_cause = reason[:4000]
            await session.commit()

    async def _process_host(
        self,
        task_id: int,
        host_id: int,
        path: str,
        scope_lines: int,
        scope_minutes: int,
        parser: LogParser,
    ) -> BatchResult:
        async with self._semaphore:
            async with self._session_factory() as session:
                host = await session.get(Host, host_id)
                if host is None:
                    return BatchResult(host_id, HostResultStatus.READ_FAILED.value, 0, 0, "主机不存在")
                await self._update_host_result(
                    session,
                    task_id,
                    host_id,
                    BatchResult(host_id, HostResultStatus.RUNNING.value, 0, 0, ""),
                )
                await session.commit()
                try:
                    credential = get_cipher().decrypt(host.credential_cipher) if host.credential_cipher else ""
                except Exception:  # noqa: BLE001
                    batch = BatchResult(host_id, HostResultStatus.READ_FAILED.value, 0, 0, "凭证解密失败")
                    await self._update_host_result(session, task_id, host_id, batch)
                    host.status = HostStatus.CREDENTIAL_ERROR.value
                    await session.commit()
                    return batch
                pull_lines = (
                    max(scope_lines, settings.collection_max_lines)
                    if scope_minutes and scope_minutes > 0
                    else scope_lines
                )
                result = await collect_host_logs(
                    HostTarget(
                        host_id=host.id,
                        address=host.address,
                        port=host.port,
                        username=host.username,
                        credential=credential,
                        use_sudo=host.use_sudo,
                    ),
                    path=path,
                    scope_lines=pull_lines,
                    timeout=float(settings.host_timeout_seconds),
                )
                entries = parser.parse("\n".join(result.lines))
                if scope_minutes and scope_minutes > 0:
                    cutoff = datetime.now(timezone.utc) - timedelta(minutes=scope_minutes)
                    entries = [e for e in entries if e.ts is None or e.ts >= cutoff]
                if scope_lines and len(entries) > scope_lines:
                    entries = entries[-scope_lines:]
                for start in range(0, len(entries), ENTRY_BATCH):
                    session.add_all(
                        [
                            LogEntry(
                                task_id=task_id,
                                host_id=host_id,
                                ts=e.ts,
                                level=e.level,
                                source=e.source,
                                message=e.message[:20000],
                                raw_text=e.raw_text[:20000],
                                is_parsed=e.is_parsed,
                            )
                            for e in entries[start : start + ENTRY_BATCH]
                        ]
                    )
                effective_lines = len(entries) if (scope_minutes and scope_minutes > 0) else result.line_count
                batch = BatchResult(host_id, result.status, effective_lines, result.duration_ms, result.error_message)
                await self._update_host_result(session, task_id, host_id, batch)
                host.status = self._host_status(result.status)
                await session.commit()
                return batch

    @staticmethod
    def _host_status(result_status: str) -> str:
        mapping = {
            HostResultStatus.SUCCESS.value: HostStatus.OK.value,
            HostResultStatus.AUTH_FAILED.value: HostStatus.AUTH_FAILED.value,
            HostResultStatus.UNREACHABLE.value: HostStatus.UNREACHABLE.value,
            HostResultStatus.READ_FAILED.value: HostStatus.READ_FAILED.value,
            HostResultStatus.TIMEOUT.value: HostStatus.UNREACHABLE.value,
        }
        return mapping.get(result_status, HostStatus.UNKNOWN.value)

    async def _update_host_result(self, session: AsyncSession, task_id: int, host_id: int, batch: BatchResult) -> None:
        row = await session.scalar(
            select(TaskHostResult).where(TaskHostResult.task_id == task_id, TaskHostResult.host_id == host_id)
        )
        if row is not None:
            row.status = batch.status
            row.line_count = batch.line_count
            row.duration_ms = batch.duration_ms
            row.error_message = batch.error_message[:2000]
        host = await session.get(Host, host_id)
        host_name = host.name if host is not None else f"host-{host_id}"
        items = self._progress.get(task_id)
        if items is None:
            items = []
            self._cache_progress(task_id, items)
        matched = False
        for item in items:
            if item.host_id == host_id:
                item.status = batch.status
                item.line_count = batch.line_count
                item.duration_ms = batch.duration_ms
                item.error_message = batch.error_message[:500]
                matched = True
        if not matched:
            items.append(
                TaskProgressItem(
                    host_id=host_id,
                    host_name=host_name,
                    status=batch.status,
                    line_count=batch.line_count,
                    duration_ms=batch.duration_ms,
                    error_message=batch.error_message[:500],
                )
            )

    async def _set_status(self, task_id: int, status: str) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = status
                await session.commit()

    async def _finish_with_status(self, task_id: int, status: str, message: str = "") -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = status
                task.error_message = message[:2000]
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()

    async def _cluster_and_save(self, task_id: int) -> list[PatternResult]:
        async with self._session_factory() as session:
            rows = list(
                await session.scalars(
                    select(LogEntry)
                    .where(LogEntry.task_id == task_id)
                    .where(LogEntry.level.in_([l.value for l in ABNORMAL_LEVELS]))
                )
            )
            inputs = [ClusterInput(level=r.level, message=r.message, host_id=r.host_id, ts=r.ts) for r in rows]
            cluster = LogCluster(threshold=settings.similarity_threshold, limit=settings.top_pattern_limit)
            results = cluster.fit(inputs)
            detect_burst(results, settings.burst_window_minutes, settings.burst_threshold)
            await session.execute(delete(AbnormalPattern).where(AbnormalPattern.task_id == task_id))
            for result in results:
                session.add(
                    AbnormalPattern(
                        task_id=task_id,
                        template=result.template[:8000],
                        level=result.level,
                        count=result.count,
                        host_count=result.host_count,
                        first_seen=result.first_seen,
                        last_seen=result.last_seen,
                        is_burst=result.is_burst,
                        samples=json.dumps(result.samples, ensure_ascii=False, default=str)[:8000],
                    )
                )
            await session.commit()
            return results

    async def _analyze_and_save(
        self,
        task_id: int,
        pattern_results: list[PatternResult],
        group_name: str,
        path: str,
        group_id: int,
    ) -> bool:
        briefs = [
            PatternBrief(
                template=r.template,
                level=r.level,
                count=r.count,
                host_count=r.host_count,
                first_seen=str(r.first_seen),
                last_seen=str(r.last_seen),
                is_burst=r.is_burst,
                samples=r.samples,
            )
            for r in pattern_results[: settings.llm_top_patterns]
        ]
        async with self._session_factory() as session:
            report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))
            if report is None:
                report = AnalysisReport(task_id=task_id, ai_status=AiStatus.RUNNING.value)
                session.add(report)
                await session.flush()
            else:
                report.ai_status = AiStatus.RUNNING.value
            if not briefs:
                report.ai_status = AiStatus.SKIPPED.value
                report.root_cause = "本次采集未检出 WARN / ERROR / FATAL 级别异常日志。"
                report.confidence = 1.0
                report.suggestions = "[]"
                await session.commit()
                return True
            terms = await build_desensitize_terms(session, group_id)
            llm_config = await load_llm_config(session)
            service = AiAnalysisService(config=llm_config)
            try:
                result = await asyncio.wait_for(
                    service.analyze(briefs, group_name=group_name, path=path, desensitize_terms=terms),
                    timeout=float(llm_config.timeout_seconds),
                )
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                logger.exception("任务 %s 的 AI 分析失败", task_id)
                report.ai_status = AiStatus.FAILED.value
                await session.commit()
                return False
            report.ai_status = AiStatus.SUCCESS.value
            report.root_cause = result.root_cause[:8000]
            report.confidence = result.confidence
            report.suggestions = json.dumps(result.suggestions, ensure_ascii=False)[:8000]
            report.raw_response = result.raw_response[:8000]
            await session.commit()
            return True


_orchestrator: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
