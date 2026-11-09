"""Request/response Pydantic của API v1 (tách khỏi domain). Xem docs/DATA-CONTRACT.md mục 5."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.domain.agent import AgentAnswer, HistoryMessage
from src.domain.documents import DocType, Language, RetrievalMethod, RetrievedChunk, SearchFilter


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IngestMetadata(_Schema):
    """Form fields đi kèm file upload ở POST /api/v1/ingest."""

    doc_type: DocType
    title: str | None = None  # Mặc định: tên file
    model: str | None = None
    model_year: int | None = None
    language: Language = Language.VI
    effective_date: date | None = None


class IngestResponse(_Schema):
    doc_id: str
    status: Literal["indexed", "duplicate", "failed"]
    num_pages: int
    num_chunks: int
    warnings: list[str] = Field(default_factory=list)


class DocumentSummary(_Schema):
    doc_id: str
    title: str
    doc_type: DocType
    model: str | None
    model_year: int | None
    num_chunks: int


class SearchRequest(_Schema):
    query: str = Field(min_length=1, max_length=2000)
    methods: list[RetrievalMethod] = ["bm25", "dense", "hybrid_rrf"]
    top_k: int = Field(default=5, ge=1, le=50)
    filters: SearchFilter | None = None


class SearchResponse(_Schema):
    query: str
    results: dict[RetrievalMethod, list[RetrievedChunk]]  # Mỗi method một danh sách riêng
    latency_ms: dict[RetrievalMethod, int]


class ChatRequest(_Schema):
    question: str = Field(min_length=1, max_length=2000)
    method: RetrievalMethod = "hybrid_rrf"
    top_k: int = Field(default=5, ge=1, le=20)
    filters: SearchFilter | None = None
    session_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=100)
    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=100)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=6)


class ChatResponse(AgentAnswer):
    pass


class ToolCallRequest(_Schema):
    arguments: dict = Field(default_factory=dict)
    question: str = Field(default="", max_length=2000)
    session_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=100)
    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=100)
    method: RetrievalMethod = "hybrid_rrf"
    filters: SearchFilter | None = None


class ContactRequest(_Schema):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(pattern=r"^(?:\+84|0)[35789][0-9]{8}$")

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value):
        if not value.strip():
            raise ValueError("Cần họ tên")
        return value.strip()

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value):
        return re.sub(r"[ .-]", "", value) if isinstance(value, str) else value


class ReviewAction(_Schema):
    action: Literal["submit", "approve", "reject", "cancel", "edit"]
    version: int = Field(ge=1)
    reason: str = Field(default="", max_length=2000)
    payload: dict | None = None


class ActivateSnapshot(_Schema):
    reason: str = Field(min_length=1, max_length=2000)


class ErrorBody(_Schema):
    code: Literal[
        "validation_error",
        "unsupported_format",
        "not_found",
        "llm_error",
        "retrieval_error",
        "internal",
    ]
    message: str


class ErrorResponse(_Schema):
    error: ErrorBody
