from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from app.core.config import settings
from app.db.session import get_session_factory
from app.models.tasks import LogEntry


async def purge_expired_entries(now: datetime | None = None) -> int:
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(days=settings.log_retention_days)
    session_factory = get_session_factory()
    async with session_factory() as session:
        result = await session.execute(delete(LogEntry).where(LogEntry.created_at < cutoff))
        await session.commit()
        return int(result.rowcount or 0)
