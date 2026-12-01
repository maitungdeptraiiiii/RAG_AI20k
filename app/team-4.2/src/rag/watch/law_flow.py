"""Bước 2 W05 (spec §5.2): người duyệt sửa / duyệt / từ chối văn bản mới -> staging -> cổng truy xuất -> công bố.

Mục đi `detected`/`held` -> `analyzing` -> `applied` | `held`. Staging dựng bằng `SnapshotManager.stage` (CURRENT
không đổi); cổng trượt hoặc kho đổi giữa chừng -> `held`, bỏ staging; đạt -> `ReleaseManager.publish_release` (công bố
+ bản phát hành mới cùng bộ gói, một bước) -> `ctx.on_published(cũ, mới)`. Kho bị ghi ngoài cổng -> `DriftError`."""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date

from rag.legal.effectivity import parse_effectivity
from rag.legal.models import DocumentRelation, LegalDocument, ReviewDecision
from rag.legal.service import LegalService
from rag.legal.snapshots import StaleStagingError
from rag.legal.store import decode
from rag.watch import W05Context
from rag.watch.gates import probe_gate, run_probes, write_report
from rag.watch.releases import DriftError
from rag.watch.store import Item, WorkflowStore

# Số hiệu / loại văn bản không sửa được ở đây: chúng quyết định document_key (từ chối mục rồi tải lại văn bản đúng).
_EDITABLE = {"effective_from", "issued_on", "title", "op_decisions"}


def _undecided(item: Item) -> list[str]:
    decisions = (item.payload.get("edits") or {}).get("op_decisions") or {}
    return [op["operation_id"] for op in item.payload.get("op_preview") or []
            if (op.get("review_status") == "pending" or op.get("conflicted")) and op["operation_id"] not in decisions]


def edit_law_change(ws: WorkflowStore, item_id: str, *, actor: str, edits: dict, expected_version: int) -> Item:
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
    payload = dict(item.payload)
    payload["edits"] = {**(payload.get("edits") or {}), **edits}
    return ws.transition(item_id, "held" if item.state == "held" else "detected", actor=actor, action="edit",
                         payload=payload, expected_version=expected_version)


def reject_law_change(ws: WorkflowStore, item_id: str, *, actor: str, reason: str) -> Item:
    return ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason)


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


def _cached_base_probes(ctx: W05Context, snapshot_id: str) -> dict:
    cache = ctx.w05_dir / "probe_cache" / f"{snapshot_id}-{ctx.gates.version}.json"
    if cache.is_file():
        return json.loads(cache.read_text(encoding="utf-8"))
    out = run_probes(ctx.snapshots.store(snapshot_id), ctx.probes, ctx.gates.probe_k)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def approve_law_change(ctx: W05Context, item_id: str, *, actor: str, note: str) -> Item:
    """Duyệt văn bản luật dưới khóa phát hành (review I3)."""
    with ctx.releases.lock():
        return _approve_law_change_locked(ctx, item_id, actor=actor, note=note)


def _approve_law_change_locked(ctx: W05Context, item_id: str, *, actor: str, note: str) -> Item:
    if not note.strip():
        raise ValueError("Ghi chú duyệt là bắt buộc")
    item = ctx.ws.get(item_id)
    if item.state not in ("detected", "held"):
        raise ValueError(f"Mục đang ở trạng thái {item.state}, không duyệt được")
    if not item.payload.get("text_changed"):     # kho có thể đã đổi từ lúc phát hiện: tính lại xung đột / thao tác chờ
        from rag.watch.detect import Found, _op_preview
        fresh = _op_preview(ctx.snapshots, Found(decode(LegalDocument, item.payload["document"]),
                                                 tuple(decode(DocumentRelation, r)
                                                       for r in item.payload.get("relations") or [])))
        if fresh != item.payload.get("op_preview"):
            item = ctx.ws.transition(item_id, item.state, actor="system", action="refresh_preview",
                                     payload={**item.payload, "op_preview": fresh},
                                     reason="Kho luật đã đổi từ lúc phát hiện: tính lại thao tác")
    known = {op["operation_id"] for op in item.payload.get("op_preview") or []}
    unknown = sorted(set((item.payload.get("edits") or {}).get("op_decisions") or {}) - known)
    if unknown and not item.payload.get("text_changed"):
        raise ValueError("Quyết định cho thao tác không có trong văn bản: " + ", ".join(unknown))
    missing = _undecided(item)
    if missing:
        raise ValueError(f"Còn {len(missing)} thao tác chưa quyết định (chờ duyệt hoặc xung đột): "
                         + ", ".join(missing[:5]))
    drift = ctx.releases.drift()                 # kho bị ghi ngoài cổng: không dựng chồng lên
    if drift:
        raise DriftError(drift)
    item = ctx.ws.transition(item_id, "analyzing", actor=actor, action="approve", reason=note)
    old = ctx.releases.current()
    work: dict = {}
    try:
        result = _stage_gate_publish(ctx, item, old, actor, note, work)
    except Exception as exc:                 # noqa: BLE001 — không để mục kẹt ở `analyzing` (review I1)
        staged = work.get("staged")
        if staged and ctx.snapshots.get(staged).status == "validated":
            ctx.snapshots.discard(staged, f"lỗi khi duyệt {item_id}: {type(exc).__name__}")
        if work.get("release_id"):
            where = f"đã tạo bản phát hành {work['release_id']}"
        elif staged and ctx.snapshots.current().snapshot_id == staged:     # hoàn tác công bố không được
            where = f"đã công bố snapshot {staged} nhưng chưa tạo bản phát hành"
        else:
            where = "chưa công bố gì"
        return ctx.ws.transition(item_id, "held", actor="system", action="error",
                                 reason=f"Lỗi khi duyệt ({where}): {type(exc).__name__}: {exc}")
    if isinstance(result, Item):              # `held`: bị cổng chặn / kho đổi giữa chừng
        return result
    new, item = result
    ctx.on_published(old, new)
    return item



def _stage_gate_publish(ctx: W05Context, item: Item, old, actor: str, note: str, work: dict):
    """Dựng staging -> cổng truy xuất -> công bố -> bản phát hành. Trả Item (`held`) nếu bị chặn, không thì
    (bản phát hành mới, mục `applied`). `work` ghi tiến độ để người gọi dọn khi có lỗi."""
    item_id = item.item_id
    doc, relations, fn = _apply(item, actor, note, ctx.ws.now())
    staged = ctx.snapshots.stage(f"w05:{item_id}", actor, fn).snapshot
    work["staged"] = staged.snapshot_id
    changed = {doc.document_key, *(r.target_key for r in relations),
               *(op.get("target_document_key") for op in item.payload.get("op_preview") or []
                 if op.get("target_document_key"))}
    base = _cached_base_probes(ctx, ctx.snapshots.current().snapshot_id)
    cand = run_probes(ctx.snapshots.store(staged.snapshot_id), ctx.probes, ctx.gates.probe_k)
    probes = probe_gate(base, cand, ctx.probes, changed)
    report = {"passed": probes["passed"], "gate_version": ctx.gates.version, "probes": {**probes, "base": base,
              "cand": cand}, "staging": staged.snapshot_id, "item_id": item_id}
    n = len([a for a in ctx.ws.audit(item_id) if a.action == "approve"])
    report_path = write_report(ctx.w05_dir / "regression", f"{item_id}-{n}", report)
    if not probes["passed"]:
        ctx.snapshots.discard(staged.snapshot_id, f"bị cổng regression chặn ({item_id})")
        work.pop("staged")
        why = ("Cổng regression chặn: câu không liên quan bị đổi: " + (", ".join(probes["regressed"]) or "không")
               + "; câu liên quan không tìm ra: " + (", ".join(probes["related_missed"]) or "không"))
        return ctx.ws.transition(item_id, "held", actor="system", action="gate_block", reason=why,
                                 payload={**item.payload, "gate_report": str(report_path)})
    digest = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    try:
        new = ctx.releases.publish_release(
            staged.snapshot_id, pack_set_id=old.pack_set_id,
            gate_report={"passed": True, "probes": {"cand": cand}, "report": str(report_path)},
            reason=f"law:{item_id}", actor=actor, record=ctx.snapshots.issue_record(item_id, digest))
    except StaleStagingError as exc:
        ctx.snapshots.discard(staged.snapshot_id, str(exc))
        work.pop("staged")
        return ctx.ws.transition(item_id, "held", actor="system", action="stale",
                                 reason="Kho luật vừa đổi trong lúc dựng — hãy duyệt lại")
    work["release_id"] = new.release_id
    item = ctx.ws.transition(item_id, "applied", actor="system", action="publish",
                             payload={**item.payload, "release_id": new.release_id, "gate_report": str(report_path)},
                             release_id=new.release_id)
    return new, item


__all__ = ["approve_law_change", "edit_law_change", "reject_law_change"]
