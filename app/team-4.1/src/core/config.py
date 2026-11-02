"""Đọc configs/*.yaml + .env (DATABASE_URL, LLM_*), trả về settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.domain.documents import RetrievalMethod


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


class RetrievalConfig(BaseModel):
    """Mục `retrieval` trong configs/*.yaml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    top_k: int = Field(default=5, ge=1)
    methods: list[RetrievalMethod] = Field(default=["bm25", "dense", "hybrid_rrf"])
    rrf_k: int = Field(default=60, ge=1)
    candidates: int = Field(default=50, ge=1)  # Top mỗi method trước khi fusion (contract mục 4)


def load_retrieval_config(path: Path) -> RetrievalConfig:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return RetrievalConfig.model_validate(data.get("retrieval") or {})
