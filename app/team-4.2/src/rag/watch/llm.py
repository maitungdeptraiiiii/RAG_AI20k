"""LLM cho các bước W05, có đo: mỗi lời gọi ghi `llm.calls`, `llm.latency_s`, `llm.chars_in`, `llm.chars_out`
(client `complete()` không trả usage nên ghi số ký tự, không gọi là token) và `llm.errors` có nhãn loại lỗi để
monitor phân biệt hết giờ / hết token / lỗi API (sửa lỗi gắn nhãn "lỗi công cụ" ở W04)."""
from __future__ import annotations

import time
from typing import Any

from rag.watch.store import WorkflowStore


def error_kind(exc: BaseException) -> str:
    text = f"{type(exc).__name__} {exc}".casefold()
    if isinstance(exc, TimeoutError) or "timeout" in text or "timed out" in text:
        return "timeout"
    if "token" in text or "context length" in text or "length" in text and "max" in text:
        return "token_limit"
    if "json" in text or "không hợp lệ" in text:
        return "bad_output"
    return "api"


class _Metered:
    def __init__(self, llm: Any, ws: WorkflowStore, step: str) -> None:
        self._llm, self._ws, self._step = llm, ws, step
        self.model_id = getattr(llm, "model_id", None)

    def complete(self, system: str, user: str) -> str:
        t0 = time.monotonic()
        labels = {"step": self._step}
        try:
            out = self._llm.complete(system, user)
        except BaseException as exc:
            self._ws.record_metric("llm.errors", 1, {**labels, "kind": error_kind(exc)})
            raise
        finally:
            self._ws.record_metric("llm.latency_s", time.monotonic() - t0, labels)
            self._ws.record_metric("llm.calls", 1, labels)
            self._ws.record_metric("llm.chars_in", len(system) + len(user), labels)
        self._ws.record_metric("llm.chars_out", len(out or ""), labels)
        return out

    def __getattr__(self, name: str) -> Any:
        return getattr(self._llm, name)


def metered(llm: Any, ws: WorkflowStore, step: str) -> Any:
    return _Metered(llm, ws, step)


__all__ = ["error_kind", "metered"]
