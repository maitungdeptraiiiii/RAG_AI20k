"""Change set: mô tả serialize được của một thay đổi kho luật. Mục bị giữ chỉ lưu change set; bản nháp được dựng lại
từ đó (trên snapshot đang công bố lúc dựng) qua trình dựng đăng ký trong `W05Context.builders`."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rag.legal.service import LegalService

if TYPE_CHECKING:
    from rag.watch import W05Context

ChangeFn = Callable[[LegalService], Any]
Builder = Callable[[dict], ChangeFn]

_LABELS = {
    "upload": "Tải lên văn bản",
    "review": "Quyết định duyệt thao tác",
    "law_item": "Văn bản luật phát hiện từ nguồn",
    "supplement": "Nạp bộ văn bản bổ sung",
    "crawl": "Thu thập văn bản từ nguồn",
    "build": "Dựng lại kho luật",
    "system": "Cập nhật hệ thống",
}


@dataclass(frozen=True)
class ChangeSet:
    type: str
    args: dict

    def to_json(self) -> dict:
        return {"type": self.type, "args": dict(self.args)}

    @classmethod
    def from_json(cls, d: dict) -> ChangeSet:
        return cls(d["type"], dict(d["args"]))

    def describe(self) -> str:
        return _LABELS.get(self.type, self.type)


def build_fn(ctx: W05Context, cs: ChangeSet) -> ChangeFn:
    """Hàm ghi kho của change set (đưa cho `SnapshotManager.stage`)."""
    builder = ctx.builders.get(cs.type)
    if builder is None:
        raise KeyError(f"Không có trình dựng cho loại thay đổi {cs.type}")
    return builder(cs.args)


def default_builders(ctx: W05Context) -> dict[str, Builder]:
    """Trình dựng không cần giao diện. `upload` và `review` do máy chủ đăng ký thêm (cần `UploadService`)."""

    def law_item(args: dict) -> ChangeFn:
        from rag.watch.law_flow import _apply
        item_id = args["item_id"]
        item = ctx.ws.get(item_id)                  # đọc lại mỗi lần dựng: gồm cả phần người xử lý đã sửa
        by = item.payload.get("applied_by") or {}   # cổng ghi trước khi dựng: ai áp dụng, ghi chú gì
        return _apply(item, by.get("actor") or "system", by.get("note") or f"Quyết định lưu trên mục {item_id}",
                      ctx.ws.now())[2]

    def supplement(args: dict) -> ChangeFn:
        from rag.legal.supplement import supplement_change
        return supplement_change(Path(args["report_path"]))

    def crawl(args: dict) -> ChangeFn:
        seeds, depth, raw_dir = Path(args["seeds"]), int(args["max_depth"]), Path(args["raw_dir"])

        def fn(svc: LegalService) -> Any:
            from rag.ingest.vbpl import VbplClient
            from rag.legal.discovery import discover, load_seeds
            return discover(VbplClient(), svc.store, load_seeds(seeds), raw_dir, max_depth=depth)
        return fn

    def unchanged(args: dict) -> ChangeFn:          # kho giữ nguyên văn bản, `stage` vẫn dựng lại phiên bản
        return lambda svc: None

    return {"law_item": law_item, "supplement": supplement, "crawl": crawl, "build": unchanged, "system": unchanged}


__all__ = ["Builder", "ChangeFn", "ChangeSet", "build_fn", "default_builders"]
