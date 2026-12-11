from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.schemas.base import ORMModel


class LlmSettingsRead(ORMModel):
    base_url: str
    model: str
    timeout_seconds: int
    api_key_configured: bool
    api_key_preview: str
    configured_in: str


class LlmSettingsUpdate(BaseModel):
    base_url: str
    model: str
    timeout_seconds: int = Field(default=120, ge=5, le=300)
    api_key: str | None = None

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        value = (value or "").strip()
        if not value.startswith(("http://", "https://")):
            raise ValueError("API 地址必须以 http:// 或 https:// 开头")
        return value

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise ValueError("模型不能为空")
        return value


class LlmTestResult(ORMModel):
    ok: bool
    message: str
