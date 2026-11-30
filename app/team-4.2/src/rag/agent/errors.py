"""Nhãn dừng của agent khi gặp ngoại lệ ngoài dự kiến: phân biệt hết giờ / hết token với lỗi công cụ thật
(bench W04: APITimeoutError và output bị cắt bị ghi nhầm là "tool_failure")."""
from __future__ import annotations

from rag.generate.llm import IncompleteCompletion

FAILURE_REASONS = ("timeout", "output_limit", "tool_failure")


def failure_reason(exc: BaseException) -> str:
    if isinstance(exc, IncompleteCompletion):
        return "output_limit"
    if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.casefold():
        return "timeout"
    return "tool_failure"


__all__ = ["FAILURE_REASONS", "failure_reason"]
