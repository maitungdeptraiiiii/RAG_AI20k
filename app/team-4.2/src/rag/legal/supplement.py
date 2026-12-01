"""Nạp văn bản đã tải (bộ bổ sung: `supplements/<phạm vi>/fetch-report.json`) vào kho luật có phiên bản.

Qua cổng `apply_change`: chép snapshot hiện tại sang snapshot mới, thêm văn bản, dựng lại phiên bản, phân tích + kiểm
cổng tự động rồi mới công bố cùng bản phát hành (snapshot cũ giữ nguyên, quay lại được); không qua cổng thì mục bị giữ
cho Admin. Chỉ nhận văn bản `downloaded` có tệp gốc đúng checksum; văn bản đã có trong kho không nạp lại. Không gọi LLM,
không duyệt nội dung pháp lý.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from rag.legal.models import LegalDocument
from rag.legal.service import LegalService
from rag.legal.store import decode


def _candidates(report_path: Path, present: set[str]) -> tuple[list[LegalDocument], dict[str, str]]:
    data = json.loads(Path(report_path).read_text(encoding="utf-8"))
    docs, skipped = [], {}
    for key, entry in (data.get("documents") or {}).items():
        raw = entry.get("legal_document")
        if entry.get("status") != "downloaded" or not raw:
            skipped[key] = f"status={entry.get('status')}"
            continue
        path = Path(raw.get("raw_text_path") or "")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != raw.get("raw_checksum"):
            skipped[key] = "checksum: tệp gốc không có hoặc không khớp"
            continue
        if key in present:
            skipped[key] = "already_present"
            continue
        docs.append(decode(LegalDocument, raw))
    return docs, skipped


def _nothing(skipped: dict[str, str]) -> ValueError:
    return ValueError("Không có văn bản nào để nạp: " + "; ".join(f"{k}: {v}" for k, v in skipped.items()))


def supplement_change(report_path: Path) -> Callable[[LegalService], dict]:
    """Hàm ghi kho: thêm các văn bản hợp lệ của báo cáo tải mà kho đang dựng chưa có; không có -> ValueError."""
    def add(svc: LegalService) -> dict:
        docs, skipped = _candidates(report_path, {d.document_key for d in svc.store.documents()})
        if not docs:
            raise _nothing(skipped)
        for doc in docs:
            svc.store.upsert_document(doc)
        return {"imported": [d.document_key for d in docs], "skipped": skipped}
    return add


def import_supplement(ctx, report_path: Path, *, actor: str):
    """Đưa các văn bản hợp lệ của báo cáo tải qua cổng (`GatewayResult`: `applied` / `held`). Không có văn bản nào để
    nạp -> ValueError (không tạo mục, không tạo snapshot), thông báo nêu lý do từng văn bản."""
    from rag.watch.changeset import ChangeSet
    from rag.watch.gateway import apply_change

    docs, skipped = _candidates(report_path, {d.document_key for d in ctx.snapshots.store().documents()})
    if not docs:
        raise _nothing(skipped)
    return apply_change(ctx, ChangeSet("supplement", {"report_path": str(Path(report_path))}),
                        source="cli:supplement", actor=actor)


__all__ = ["import_supplement", "supplement_change"]
