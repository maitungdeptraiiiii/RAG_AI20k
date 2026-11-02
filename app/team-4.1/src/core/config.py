"""Đọc configs/*.yaml + .env (DATABASE_URL, LLM_*), trả về settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Biến môi trường, xem `.env.example`. Tên field = tên biến viết thường."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str | None = None

    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: SecretStr | None = None

    embedding_model: str = "openai/text-embedding-3-small"
    embedding_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_api_key: SecretStr | None = None

    data_dir: Path = Path("../../data/team-4.1")
    config_path: Path = Path("configs/base.yaml")


@lru_cache
def get_settings() -> Settings:
    """Settings dùng chung toàn app; đọc .env một lần."""
    return Settings()
