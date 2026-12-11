from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import CredentialDecryptError, get_cipher
from app.models.settings import SystemSetting

KEY_API_KEY = "llm_api_key"
KEY_BASE_URL = "llm_base_url"
KEY_MODEL = "llm_model"
KEY_TIMEOUT = "llm_timeout_seconds"

LLM_KEYS = (KEY_API_KEY, KEY_BASE_URL, KEY_MODEL, KEY_TIMEOUT)


@dataclass
class LlmConfig:
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    timeout_seconds: int = 120


async def _stored_values(session: AsyncSession) -> dict[str, str]:
    rows = list(
        await session.scalars(select(SystemSetting).where(SystemSetting.key.in_(LLM_KEYS)))
    )
    return {row.key: row.value for row in rows}


async def llm_settings_in_db(session: AsyncSession) -> bool:
    """True when at least one LLM value was stored from the web UI."""
    return bool(await _stored_values(session))


async def load_llm_config(session: AsyncSession) -> LlmConfig:
    """Effective LLM config: DB values first, env settings per-field fallback."""
    stored = await _stored_values(session)
    api_key = stored.get(KEY_API_KEY, "")
    if api_key:
        try:
            api_key = get_cipher().decrypt(api_key)
        except Exception:  # noqa: BLE001 - cipher not initialised or legacy plaintext
            pass  # fall back to the raw stored value
    timeout_raw = stored.get(KEY_TIMEOUT, "")
    try:
        timeout = int(timeout_raw) if timeout_raw else settings.llm_timeout_seconds
    except ValueError:
        timeout = settings.llm_timeout_seconds
    return LlmConfig(
        api_key=api_key,
        base_url=stored.get(KEY_BASE_URL, "") or settings.llm_base_url,
        model=stored.get(KEY_MODEL, "") or settings.llm_model,
        timeout_seconds=timeout,
    )


async def save_llm_config(
    session: AsyncSession,
    *,
    base_url: str | None = None,
    model: str | None = None,
    timeout_seconds: int | None = None,
    api_key: str | None = None,
) -> None:
    """Upsert LLM settings. An empty/None api_key means "keep the existing key"."""
    values: dict[str, str] = {}
    if base_url is not None:
        values[KEY_BASE_URL] = base_url
    if model is not None:
        values[KEY_MODEL] = model
    if timeout_seconds is not None:
        values[KEY_TIMEOUT] = str(timeout_seconds)
    if api_key:
        try:
            values[KEY_API_KEY] = get_cipher().encrypt(api_key)
        except Exception:  # noqa: BLE001 - cipher not initialised (e.g. tests)
            values[KEY_API_KEY] = api_key
    for key, value in values.items():
        row = await session.get(SystemSetting, key)
        if row is None:
            session.add(SystemSetting(key=key, value=value))
        else:
            row.value = value
    await session.flush()
