from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api.routers import auth, hosts, host_groups, log_sources, ops, parsing_rules, reports, settings as settings_router, tasks
from app.core.config import settings
from app.core.crypto import init_cipher
from app.core.security import hash_password
from app.db.seed import repair_unparsed_log_entries, seed_parsing_rules
from app.db.session import dispose_engine, get_session_factory, init_engine
from app.models.assets import User
from app.services.orchestrator import get_orchestrator
from app.services.retention import purge_expired_entries
from app.services.scheduler import InspectionScheduler

logger = logging.getLogger("uvicorn.error")


_scheduler: InspectionScheduler | None = None


async def bootstrap_admin() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        existing = await session.scalar(
            select(User).where(User.username == settings.admin_username)
        )
        if existing is None:
            session.add(User(username=settings.admin_username, password_hash=hash_password(settings.admin_password)))
            await session.commit()
            logger.info("已创建初始管理员账号: %s", settings.admin_username)
        else:
            # 管理员密码只在首次创建时按 ADMIN_PASSWORD 设置，之后改 .env
            # 不会改动已有密码（否则每次重启都会悄悄改回 .env 的值）。
            # 要改密码：先在库里删除该管理员行，再重启 backend 重建。
            logger.info(
                "管理员账号 %s 已存在，密码不随 ADMIN_PASSWORD 变更",
                settings.admin_username,
            )


async def start_background() -> None:
    global _scheduler
    _scheduler = InspectionScheduler(get_session_factory())
    try:
        await _scheduler.load_from_db()
        _scheduler.start()
    except Exception:
        logger.exception("巡检调度器启动失败")
    try:
        await purge_expired_entries()
    except Exception:
        logger.exception("日志保留清理失败")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler
    init_cipher(
        settings.credential_master_key,
        settings.credential_key_version,
        fallback_secret=settings.jwt_secret_key,
    )
    init_engine()
    async with get_session_factory()() as session:
        await seed_parsing_rules(session)
        try:
            repaired = await repair_unparsed_log_entries(session)
            if repaired:
                logger.info("已自动修复 %d 条历史未解析时间戳日志记录", repaired)
        except Exception:
            logger.exception("修复历史日志时间戳失败")
    await bootstrap_admin()
    await start_background()
    try:
        yield
    finally:
        if _scheduler is not None:
            _scheduler.shutdown()
            _scheduler = None
        await dispose_engine()


def create_app() -> FastAPI:
    application = FastAPI(title=settings.app_name, lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    prefix = settings.api_prefix
    application.include_router(auth.router, prefix=prefix)
    application.include_router(host_groups.router, prefix=prefix)
    application.include_router(hosts.router, prefix=prefix)
    application.include_router(parsing_rules.router, prefix=prefix)
    application.include_router(log_sources.router, prefix=prefix)
    application.include_router(tasks.router, prefix=prefix)
    application.include_router(reports.router, prefix=prefix)
    application.include_router(settings_router.router, prefix=prefix)
    application.include_router(ops.schedules_router, prefix=prefix)
    application.include_router(ops.channels_router, prefix=prefix)
    application.include_router(ops.audit_router, prefix=prefix)
    application.include_router(ops.dashboard_router, prefix=prefix)
    get_orchestrator()
    return application


app = create_app()


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
