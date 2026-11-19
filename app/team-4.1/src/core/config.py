"""Đọc configs/*.yaml + .env (DATABASE_URL, LLM_*), trả về settings."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.domain.documents import RetrievalMethod
from src.domain.evaluation import MAX_RUN_HITS

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"  # Dùng chung cho embedding và LLM
_PROMPT_HEADER_COMMENT = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


class Settings(BaseSettings):
    """Biến môi trường, xem `.env.example`. Tên field = tên biến viết thường."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str | None = None

    llm_provider: str = "openrouter"  # openai | openrouter | gemini, kiểm tra ở make_llm
    llm_model: str = ""
    llm_api_key: SecretStr | None = None

    embedding_model: str = "openai/text-embedding-3-small"
    embedding_dim: int = Field(default=1536, ge=1)  # Phải khớp số chiều gốc của embedding_model
    embedding_base_url: str = OPENROUTER_BASE_URL
    openrouter_api_key: SecretStr | None = None

    data_dir: Path = Path("../../data/team-4.1")
    config_path: Path = Path("configs/base.yaml")
    # Use pinned reviewed PDF text through the common ingestion/index/export workflow.
    reviewed_ocr: bool = False
    # Ghim snapshot API phục vụ theo chunk config có sẵn trong DB (vd. 2b6fa32c); trống: tính từ
    # config. Ingest qua API vẫn ghi theo config, nên tài liệu mới không hiện khi đang ghim.
    chunk_config_hash: str | None = None

    # True: API dùng service giả đọc fixture (không cần DB, không cần API key).
    use_fakes: bool = False
    # Địa chỉ API mà UI gọi.
    api_base_url: str = "http://localhost:8000/api/v1"
    max_upload_mb: int = Field(default=25, ge=1)
    admin_api_keys: SecretStr = SecretStr("")


@lru_cache
def get_settings() -> Settings:
    """Settings dùng chung toàn app; đọc .env một lần."""
    return Settings()


class RerankConfig(BaseModel):
    """Mục `retrieval.rerank`: xếp lại ứng viên trước khi trả lời (/chat, scripts.ask, agent)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    backend: Literal["openrouter", "jev"] = "openrouter"  # jev: TypeSafe Jev, giữ để eval
    model: str = "mongodb/rerank-3"  # jev: typesafe/jev-1.14
    candidates: int = Field(default=20, ge=1, le=100)  # Số ứng viên đưa vào reranker


class RetrievalConfig(BaseModel):
    """Mục `retrieval` trong configs/*.yaml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    top_k: int = Field(default=5, ge=1, le=MAX_RUN_HITS)
    methods: list[RetrievalMethod] = Field(default=["bm25", "dense", "hybrid_rrf"])
    rrf_k: int = Field(default=60, ge=1)
    candidates: int = Field(default=50, ge=1)  # Top mỗi method trước khi fusion (contract mục 4)
    rerank: RerankConfig | None = None  # None: không rerank

    @model_validator(mode="after")
    def _check_candidates(self) -> RetrievalConfig:
        # Ít candidates hơn top_k thì hybrid trả thiếu kết quả dù corpus đủ chunk khớp
        if self.candidates < self.top_k:
            raise ValueError(f"candidates ({self.candidates}) phải >= top_k ({self.top_k})")
        # Hybrid trả tối đa `candidates` mỗi method: rerank xin nhiều hơn thì nhận thiếu ứng viên
        if self.rerank is not None and self.rerank.candidates > self.candidates:
            raise ValueError(
                f"rerank.candidates ({self.rerank.candidates}) "
                f"phải <= candidates ({self.candidates})"
            )
        return self


def load_retrieval_config(path: Path) -> RetrievalConfig:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return RetrievalConfig.model_validate(data.get("retrieval") or {})


class FigureConfig(BaseModel):
    """Mục `ingestion.figures` trong configs/*.yaml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = False
    prompt: Path = Path("prompts/figure.v1.md")  # Tương đối theo thư mục file config
    vlm_model: str | None = None  # None: dùng LLM_MODEL. Model trả lời có thể yếu về đọc hình
    min_size_pt: float = Field(default=40, gt=0)  # Bỏ cụm nét nhỏ hơn: icon lẻ, dấu gạch
    bbox_padding_pt: float = Field(default=15, ge=0)
    render_dpi: int = Field(default=200, ge=72)
    margin_top_pt: float = Field(default=30, ge=0)  # Dải header, footer không chứa hình
    margin_bottom_pt: float = Field(default=34, ge=0)
    vlm_workers: int = Field(default=4, ge=1)  # Gọi song song; PDF có vài chục hình


class IngestionConfig(BaseModel):
    """Mục `ingestion` trong configs/*.yaml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunker: Literal["fixed", "structured"] = "fixed"
    chunk_size: int = 800
    chunk_overlap: int = 100
    figures: FigureConfig = FigureConfig()


def load_ingestion_config(path: Path, default_vlm_model: str = "") -> IngestionConfig:
    """Prompt tính theo thư mục file config; `figures.vlm_model` đã chốt, mặc định `LLM_MODEL`."""
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    config = IngestionConfig.model_validate(data.get("ingestion") or {})
    model = config.figures.vlm_model or default_vlm_model
    if config.figures.enabled and not model:
        raise ValueError("ingestion.figures cần vlm_model hoặc LLM_MODEL, hoặc enabled: false")
    figures = config.figures.model_copy(
        update={"prompt": path.parent / config.figures.prompt, "vlm_model": model}
    )
    return config.model_copy(update={"figures": figures})


def load_prompt(path: Path) -> tuple[str, str]:
    """Trả (version, template). version = tên file bỏ đuôi (`answer.v2`).

    Bỏ comment HTML đầu file: đó là ghi chú cho người sửa prompt, không gửi cho LLM.
    """
    text = path.read_text(encoding="utf-8")
    return path.stem, _PROMPT_HEADER_COMMENT.sub("", text, count=1)


class GenerationConfig(BaseModel):
    """Mục `generation` trong configs/*.yaml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: Path = Path("prompts/answer.v2.md")  # Tương đối theo thư mục file config
    max_context_chunks: int = Field(default=5, ge=1)


class AgentConfig(BaseModel):
    """Mục `agent` trong configs/*.yaml (docs/design/AGENT-TOOLS.md §2.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: Path = Path("prompts/agent.v4.md")  # Tương đối theo thư mục file config
    max_steps: int = Field(default=6, ge=1)  # Số lượt gọi LLM, kể cả lượt cuối không có tool
    max_tool_calls: int = Field(default=8, ge=1)
    max_same_call: int = Field(default=2, ge=1)  # Cùng tool + cùng input quá số này → chặn
    top_k: int = Field(default=5, ge=1, le=8)  # Số chunk mỗi lần search_docs
    max_history_turns: int = Field(default=6, ge=0)
    total_timeout_s: float = Field(default=45, gt=0, le=120)  # Wall-clock cho cả request
    # Trần token (input + output) cả request; tới 80% thì ép final_answer
    max_total_tokens: int = Field(default=24000, ge=100)


def load_agent_config(path: Path) -> AgentConfig:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    config = AgentConfig.model_validate(data.get("agent") or {})
    return config.model_copy(update={"prompt": path.parent / config.prompt})


def load_generation_config(path: Path) -> GenerationConfig:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    config = GenerationConfig.model_validate(data.get("generation") or {})
    return config.model_copy(update={"prompt": path.parent / config.prompt})


class ToolAgentConfig(BaseModel):
    """Mục `tool_agent` trong configs/*.yaml: agent chín tool (src/agent/tool_loop.py)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: Path = Path("prompts/tool_agent.v1.md")
    max_steps: int = Field(default=6, ge=1, le=20)
    max_tool_calls: int = Field(default=8, ge=1, le=30)
    max_same_call: int = Field(default=2, ge=1, le=5)
    tool_timeout_s: float = Field(default=10, gt=0, le=60)
    total_timeout_s: float = Field(default=45, gt=0, le=120)
    max_total_tokens: int = Field(default=24000, ge=100)
    max_output_tokens: int = Field(default=1500, ge=100, le=8000)
    max_cost_usd: float | None = Field(default=None, gt=0)
    input_usd_per_million: float | None = Field(default=None, ge=0)
    output_usd_per_million: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def cost(self):
        if self.max_cost_usd is not None and (
            self.input_usd_per_million is None or self.output_usd_per_million is None
        ):
            raise ValueError("USD budget cần cấu hình giá input/output của model")
        return self


def load_tool_agent_config(path: Path) -> ToolAgentConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    config = ToolAgentConfig.model_validate(data.get("tool_agent") or {})
    return config.model_copy(update={"prompt": path.parent / config.prompt})
