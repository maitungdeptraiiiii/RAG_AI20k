"""Hợp đồng tool và bằng chứng dùng chung giữa CLI, agent, API."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from src.domain.documents import RetrievalMethod, RetrievedChunk, SearchFilter
from src.domain.structured import StrictModel, ToolDataset


def today_vn() -> date:
    """Ngày hiện tại theo giờ Việt Nam (server có thể chạy UTC: 0h–7h sáng vẫn là hôm qua)."""
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


class ToolSource(StrictModel):
    kind: Literal["chunk", "table", "locator", "catalog", "request"]
    ref: str
    title: str
    source_uri: str
    locator: str
    quote: str = Field(max_length=300)
    doc_id: str | None = None
    chunk_id: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    effective_date: date | None = None
    valid_to: date | None = None
    retrieved_at: datetime | None = None
    generated: bool = False

    @model_validator(mode="after")
    def identity(self):
        if self.kind in ("chunk", "table") and not self.doc_id:
            raise ValueError("Nguồn chunk/table cần doc_id")
        if self.kind == "chunk" and not self.chunk_id:
            raise ValueError("Nguồn chunk cần chunk_id")
        return self


class ToolResult(StrictModel):
    status: Literal["ok", "need_info", "no_data", "conflict"]
    result: dict[str, Any] = Field(default_factory=dict)
    sources: list[ToolSource] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ToolError(StrictModel):
    code: Literal["invalid_input", "not_permitted", "timeout", "internal"]
    message: str


class ToolFailure(Exception):
    def __init__(self, code: str, message: str):
        self.error = ToolError(code=code, message=message)
        super().__init__(message)


@dataclass
class ToolContext:
    """Ngữ cảnh một request. Tool bảng đọc DB qua `queries` trong phạm vi `snapshot_id`.

    `dataset` (toàn bộ dữ kiện của snapshot) chỉ dành cho tool cũ có `needs_dataset`; registry nạp
    qua `load_dataset` khi tool đó được gọi lần đầu, không nạp sẵn mỗi request.
    """

    trace_id: str
    session_id: str
    request_id: str
    snapshot_id: str | None = None
    catalog: list[dict] = field(default_factory=list)
    queries: Any = None  # VehicleQueries
    dataset: ToolDataset | None = None
    load_dataset: Callable[[], ToolDataset] | None = None
    question: str = ""
    as_of: date = field(default_factory=today_vn)
    method: RetrievalMethod = "hybrid_rrf"
    top_k: int = 5
    filters: SearchFilter | None = None
    deadline: float = field(default_factory=lambda: time.monotonic() + 45)
    write_allowed: bool = False
    warranty_checks: dict[str, ToolResult] = field(default_factory=dict)
    chunks: dict[str, RetrievedChunk] = field(default_factory=dict)
    draft_id: str | None = None
    actions: list[dict] = field(default_factory=list)
    # Vị trí trình duyệt người dùng chia sẻ (lat, lng); không đưa cho LLM, không ghi trace
    user_location: tuple[float, float] | None = None
    user_location_accuracy_m: float | None = None  # Sai số trình duyệt báo; theo mạng: vài km
    # find_location ghi lại: địa điểm đã trả theo `loại|ref` (để dựng thẻ), và cờ cần vị trí
    locations: dict[str, dict] = field(default_factory=dict)
    location_requested: bool = False

    def remaining(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ToolFailure("timeout", "Đã hết thời gian xử lý")
        return left
