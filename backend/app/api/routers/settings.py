from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.db.session import get_session
from app.models.assets import User
from app.schemas.settings import LlmSettingsRead, LlmSettingsUpdate, LlmTestResult
from app.services.ai import AiAnalysisError, AiAnalysisService, PatternBrief
from app.services.llm_settings import (
    llm_settings_in_db,
    load_llm_config,
    save_llm_config,
)

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/llm", response_model=LlmSettingsRead)
async def get_llm_settings(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> LlmSettingsRead:
    config = await load_llm_config(session)
    in_db = await llm_settings_in_db(session)
    key = config.api_key
    return LlmSettingsRead(
        base_url=config.base_url,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
        api_key_configured=bool(key),
        api_key_preview=f"...{key[-4:]}" if key else "",
        configured_in="db" if in_db else "env",
    )


@router.put("/llm", response_model=LlmSettingsRead)
async def update_llm_settings(
    payload: LlmSettingsUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> LlmSettingsRead:
    await save_llm_config(
        session,
        base_url=payload.base_url,
        model=payload.model,
        timeout_seconds=payload.timeout_seconds,
        api_key=payload.api_key or None,
    )
    await write_audit(session, current_user, "update_llm_settings", "llm_settings", "")
    await session.commit()
    return await get_llm_settings(session, current_user)


@router.post("/llm/test", response_model=LlmTestResult)
async def test_llm_settings(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> LlmTestResult:
    config = await load_llm_config(session)
    service = AiAnalysisService(config=config)
    try:
        await service.analyze(
            [PatternBrief(template="connection refused by upstream", level="ERROR", count=3, host_count=1)]
        )
    except AiAnalysisError as exc:
        return LlmTestResult(ok=False, message=str(exc))
    except Exception as exc:  # noqa: BLE001 - bad key / unreachable endpoint must not 500
        return LlmTestResult(ok=False, message=f"测试失败: {exc}")
    return LlmTestResult(ok=True, message="测试成功：大模型已返回分析结果")
