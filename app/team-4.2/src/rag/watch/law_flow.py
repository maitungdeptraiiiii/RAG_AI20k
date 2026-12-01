"""Bước 2 W05 (spec §5.2; Đợt 2): văn bản mới đi qua cổng (`rag.watch.gateway`). Đạt thì tự áp dụng; mục bị giữ
(`held`) thì Admin sửa rồi áp dụng đúng bản đã xem (digest), hoặc từ chối.

`_apply` là hàm ghi kho của một mục (gồm phần người xử lý đã sửa); trình dựng `law_item` của cổng gọi nó."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
from datetime import date

from rag.legal.effectivity import parse_effectivity
from rag.legal.models import DocumentRelation, LegalDocument, ReviewDecision
from rag.legal.service import LegalService
from rag.legal.store import decode
from rag.watch import W05Context
from rag.watch.gateway import apply_held, reject_held
from rag.watch.store import InvalidTransition, Item, WorkflowStore

log = logging.getLogger(__name__)

# Số hiệu / loại văn bản không sửa được ở đây: chúng quyết định document_key (từ chối mục rồi tải lại văn bản đúng).
_EDITABLE = {"effective_from", "issued_on", "title", "op_decisions"}


def _undecided(item: Item) -> list[str]:
    decisions = (item.payload.get("edits") or {}).get("op_decisions") or {}
    return [op["operation_id"] for op in item.payload.get("op_preview") or []
            if (op.get("review_status") == "pending" or op.get("conflicted")) and op["operation_id"] not in decisions]


def edit_law_change(ws: WorkflowStore, item_id: str, *, actor: str, edits: dict, expected_version: int) -> Item:
    """Lưu phần người xử lý sửa trên mục `held` / `detected` (trạng thái giữ nguyên); dùng ở lần dựng kế tiếp."""
    unknown = set(edits) - _EDITABLE
    if unknown:
        raise ValueError(f"Không sửa được: {sorted(unknown)}")
    for name, label in (("effective_from", "Ngày hiệu lực"), ("issued_on", "Ngày ban hành")):
        if edits.get(name) is not None:
            try:
                date.fromisoformat(str(edits[name]))
            except ValueError:
                raise ValueError(f"{label} phải dạng YYYY-MM-DD") from None
    if "title" in edits and not str(edits["title"] or "").strip():
        raise ValueError("Tên văn bản không được để trống")
    for op_id, action in (edits.get("op_decisions") or {}).items():
        if action not in ("approve", "reject"):
            raise ValueError(f"Quyết định cho thao tác {op_id} phải là approve hoặc reject")
    item = ws.get(item_id)
    if item.state not in ("held", "detected"):
        raise InvalidTransition(f"Mục đang ở trạng thái {item.state}, không sửa được")
    payload = dict(item.payload)
    payload["edits"] = {**(payload.get("edits") or {}), **edits}
    return ws.transition(item_id, item.state, actor=actor, action="edit", payload=payload,
                         expected_version=expected_version)


def apply_law_change(ctx: W05Context, item_id: str, *, actor: str, note: str, digest: str,
                     content_version: int) -> Item:
    """Admin áp dụng mục `held` đúng bản đã xem. Trả mục `applied`, hoặc vẫn `held` khi nội dung dựng lại khác bản đã
    xem. Dựng / phân tích lỗi -> ValueError (mục `held`, lý do trong audit)."""
    if not (digest or "").strip():
        raise ValueError("Cần digest của bản đã xem")
    result = apply_held(ctx, item_id, actor=actor, digest=digest.strip(), note=note,
                        expected_version=content_version)
    if result.status == "error":
        raise ValueError(result.error)
    if result.status == "held":
        return _refresh_preview(ctx, result.item)
    return result.item


def _refresh_preview(ctx: W05Context, item: Item) -> Item:
    """Kho có thể đã đổi từ lúc phát hiện: tính lại bảng thao tác (xung đột / chờ duyệt) để người xử lý quyết định được.
    Chỉ là phần hiển thị (không nằm trong digest) nên lỗi ở đây không làm hỏng thao tác."""
    from rag.watch.detect import Found, _op_preview
    if item.payload.get("text_changed") or not item.payload.get("document"):
        return item
    try:
        found = Found(decode(LegalDocument, item.payload["document"]),
                      tuple(decode(DocumentRelation, r) for r in item.payload.get("relations") or []))
        fresh = _op_preview(ctx.snapshots, found)
        if fresh == item.payload.get("op_preview"):
            return item
        return ctx.ws.transition(item.item_id, item.state, actor="system", action="refresh_preview",
                                 payload={**item.payload, "op_preview": fresh}, expected_version=item.content_version,
                                 reason="Kho luật đã đổi từ lúc phát hiện: tính lại thao tác")
    except Exception:                       # noqa: BLE001
        log.exception("Không tính lại được bảng thao tác của mục %s", item.item_id)
        return ctx.ws.get(item.item_id)


def reject_law_change(ctx: W05Context, item_id: str, *, actor: str, reason: str) -> Item:
    """Từ chối: kho không đổi. Mục `held` đi qua cổng (mục đã có bản phát hành thì không từ chối được)."""
    if ctx.ws.get(item_id).state == "held":
        return reject_held(ctx, item_id, actor=actor, reason=reason)
    return ctx.ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason)


def _apply(item: Item, actor: str, note: str, now):
    doc = decode(LegalDocument, item.payload["document"])
    edits = item.payload.get("edits") or {}
    if edits.get("effective_from"):
        doc = replace(doc, vbpl_effective_from=date.fromisoformat(edits["effective_from"]))
    if edits.get("issued_on"):
        doc = replace(doc, issued_on=date.fromisoformat(edits["issued_on"]))
    if edits.get("title"):
        doc = replace(doc, title=str(edits["title"]).strip())
    relations = [decode(DocumentRelation, r) for r in item.payload.get("relations") or []]
    decisions = edits.get("op_decisions") or {}
    new_from = date.fromisoformat(edits["effective_from"]) if edits.get("effective_from") else None

    def fn(svc: LegalService) -> dict:
        svc.store.upsert_document(doc)
        for r in relations:
            svc.store.add_relation(r)
        svc.plan_operations(doc.document_key)
        for op_id, action in decisions.items():
            if svc.store.operation(op_id) is None:
                raise ValueError(f"Thao tác {op_id} không còn trong kho dựng — hãy tải lại mục")
            review = svc.store.review_item(f"op:{op_id}")
            if review is not None and review.status == "open":
                svc.decide(ReviewDecision(f"op:{op_id}", action, actor, note, {}, now))
            else:                   # thao tác tự nhận (vd. bị xung đột sau): ghi thẳng quyết định của người
                svc.store.set_review(op_id, "approved" if action == "approve" else "rejected", actor, note, now)
        if new_from is not None:
            _redate(svc, doc.document_key, new_from, actor, note, now)
        return {"document_key": doc.document_key}
    return doc, relations, fn


def _redate(svc: LegalService, key: str, new_from: date, actor: str, note: str, now) -> None:
    """Ngày hiệu lực người duyệt nhập thay cho ngày chung đọc từ text: thao tác đang mang ngày chung (hoặc chưa có ngày)
    được thay bằng bản sửa của người (cùng cơ chế "sửa lại" của luồng duyệt luật); thao tác có ngày riêng giữ nguyên."""
    default = parse_effectivity(svc.provisions_for(key)).default_from
    for op in svc.store.operations(source_key=key):
        if op.effective_from not in (default, None) or op.effective_from == new_from:
            continue
        new_id = hashlib.sha1(f"{op.operation_id}|effective_from|{new_from.isoformat()}".encode()).hexdigest()[:16]
        svc.store.supersede_operation(op.operation_id, replace(
            op, operation_id=new_id, effective_from=new_from, review_status="approved", reviewer=actor,
            review_note=note, reviewed_at=now), actor, f"ngày hiệu lực do người duyệt sửa: {note}", now)


__all__ = ["apply_law_change", "edit_law_change", "reject_law_change"]
