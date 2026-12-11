from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ai-log-analysis"
    api_prefix: str = "/api"

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/ai_log_analysis",
        description="SQLAlchemy 异步数据库连接串",
    )
    database_echo: bool = False

    jwt_secret_key: str = "change-me-in-production-please-use-a-long-random-value"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    credential_master_key: str = ""
    credential_key_version: int = 1

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 120
    llm_max_retries: int = 3
    llm_top_patterns: int = 5

    max_concurrent_ssh: int = 20
    batch_size: int = 50
    host_timeout_seconds: int = 60
    log_retention_days: int = 30
    collection_max_lines: int = 20000
    ssh_verify_host_key: bool = True
    ssh_known_hosts_path: str = "~/.ssh/known_hosts"

    burst_window_minutes: int = 5
    burst_threshold: int = 100
    similarity_threshold: float = 0.7
    top_pattern_limit: int = 20

    default_scope_lines: int = 2000
    default_scope_minutes: int = 0
    log_timezone: str = "Asia/Shanghai"

    admin_username: str = "admin"
    admin_password: str = "admin12345"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
