from __future__ import annotations

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.enums import TERMINAL_TASK_STATUSES, TriggerType
from app.models.ops import Schedule, ScheduleFire
from app.models.tasks import CollectionTask
from app.services.orchestrator import get_orchestrator

logger = logging.getLogger(__name__)


class SchedulerError(Exception):
    pass


class InspectionScheduler:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._scheduler = AsyncIOScheduler(timezone="UTC")

    def start(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start()

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    def add_retention_job(self) -> None:
        from app.services.retention import purge_expired_entries

        job_id = "system-log-retention"
        if self._scheduler.get_job(job_id) is None:
            trigger = CronTrigger.from_crontab("0 3 * * *", timezone="UTC")
            self._scheduler.add_job(purge_expired_entries, trigger=trigger, id=job_id, misfire_grace_time=3600)

    async def load_from_db(self) -> None:
        async with self._session_factory() as session:
            schedules = list(await session.scalars(select(Schedule)))
        for schedule in schedules:
            if schedule.enabled:
                self._add(schedule.id, schedule.cron_expr)
        self.add_retention_job()

    def _add(self, schedule_id: int, cron_expr: str) -> None:
        job_id = f"schedule-{schedule_id}"
        if self._scheduler.get_job(job_id) is not None:
            self._scheduler.remove_job(job_id)
        try:
            trigger = CronTrigger.from_crontab(cron_expr, timezone="UTC")
        except ValueError as exc:
            raise SchedulerError(f"cron 表达式无效: {exc}") from exc
        self._scheduler.add_job(self._fire, trigger=trigger, id=job_id, args=[schedule_id], misfire_grace_time=300)

    def remove(self, schedule_id: int) -> None:
        job_id = f"schedule-{schedule_id}"
        if self._scheduler.get_job(job_id) is not None:
            self._scheduler.remove_job(job_id)

    def next_fire_time(self, schedule_id: int) -> datetime | None:
        job = self._scheduler.get_job(f"schedule-{schedule_id}")
        # APScheduler 3.x 的 Job 没有 next_fire_time 属性，下次触发时间叫 next_run_time。
        # 之前写错导致新建/修改定时任务时 AttributeError → 500。
        return job.next_run_time if job else None

    async def _fire(self, schedule_id: int) -> None:
        fire_time = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        async with self._session_factory() as session:
            schedule = await session.get(Schedule, schedule_id)
            if schedule is None or not schedule.enabled:
                return
            if schedule.last_task_id:
                last_task = await session.get(CollectionTask, schedule.last_task_id)
                if last_task is not None and last_task.status not in TERMINAL_TASK_STATUSES:
                    try:
                        session.add(ScheduleFire(schedule_id=schedule_id, fire_time=fire_time, skipped=True))
                        await session.commit()
                    except IntegrityError:
                        await session.rollback()
                    return
            try:
                session.add(ScheduleFire(schedule_id=schedule_id, fire_time=fire_time))
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return
            source_id = schedule.source_id
            schedule.next_fire_at = self.next_fire_time(schedule_id)
        orchestrator = get_orchestrator()
        task_id = await orchestrator.create_task(source_id=source_id, host_ids=[], trigger_type=TriggerType.SCHEDULE.value)
        async with self._session_factory() as session:
            schedule = await session.get(Schedule, schedule_id)
            if schedule is not None:
                schedule.last_task_id = task_id
                fire = await session.scalar(
                    select(ScheduleFire).where(ScheduleFire.schedule_id == schedule_id, ScheduleFire.fire_time == fire_time)
                )
                if fire is not None:
                    fire.task_id = task_id
                await session.commit()
        await orchestrator.run_task(task_id)
