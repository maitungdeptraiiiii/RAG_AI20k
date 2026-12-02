"""Bản phát hành thay đổi gì so với bản trước (cho Admin): văn bản luật mới và nguồn, quan hệ thay thế / sửa đổi, điều
khoản thêm / sửa / bỏ, thao tác sửa đổi, kết quả các cổng; với bản cập nhật gói: giá trị luật cũ -> mới. Hợp đồng chỉ
có con số tổng (chi tiết hợp đồng thuộc chủ hợp đồng). Chỉ đọc lại các mục đã lưu, không tính lại."""
from __future__ import annotations

from collections import Counter
from typing import Any

from rag.watch import W05Context
from rag.watch.releases import Release
from rag.watch.user_view import change_label, provision_label

SOURCE_URL = "https://vbpl.vn/van-ban/chi-tiet/{id}"
RELATION_LABEL = {"THAY_THE": "Thay thế", "BAI_BO": "Bãi bỏ", "SUA_DOI_BO_SUNG": "Sửa đổi, bổ sung",
                  "HOP_NHAT": "Hợp nhất"}
PROVISION_KIND = {"added": "Thêm", "changed": "Sửa", "removed": "Bỏ"}
MAX_ITEMS = 80


def _kind(rel: Release) -> str:
    if rel.rolled_back_to is not None:
        return "rollback"
    if rel.parent_release_id is None:
        return "bootstrap"
    if rel.reason.startswith("law:"):
        return "law"
    if rel.reason.startswith("pack:"):
        return "pack"
    return "other"


def _brief(rel: Release | None) -> dict | None:
    if rel is None:
        return None
    return {"release_id": rel.release_id, "legal_snapshot_id": rel.legal_snapshot_id, "pack_set_id": rel.pack_set_id,
            "created_at": rel.created_at.isoformat()}


def _title(ctx: W05Context, rel: Release, key: str) -> str:
    try:
        doc = ctx.snapshots.store(rel.legal_snapshot_id).document(key)
    except Exception:  # noqa: BLE001 - snapshot đã lưu trữ / hỏng: hiện bằng mã
        doc = None
    return doc.title if doc is not None else key


def _law(ctx: W05Context, rel: Release, item_id: str) -> tuple[dict, int]:
    p = ctx.ws.get(item_id).payload
    doc = p.get("document") or {}
    vbpl = doc.get("vbpl_id")
    diff = p.get("diff") or []
    counts = Counter(d.get("kind") for d in diff)
    items = [{"document_key": d.get("document_key"), "provision_id": d.get("provision_id"),
              "label": provision_label(d.get("provision_id")), "kind": d.get("kind"),
              "kind_label": PROVISION_KIND.get(d.get("kind"), d.get("kind")),
              "valid_from": (d.get("after") or d.get("before") or {}).get("valid_from")} for d in diff[:MAX_ITEMS]]
    ops = [{"type": o.get("type"), "label": change_label(o.get("type") or ""),
            "target_key": o.get("target_document_key"), "target_title": _title(ctx, rel, o.get("target_document_key"))
            if o.get("target_document_key") else None,
            "provision": provision_label(o.get("target")) if o.get("target") and "#" in str(o.get("target")) else
            "Toàn văn bản", "effective_from": o.get("effective_from")} for o in p.get("op_preview") or []]
    relations = [{"relation": r.get("relation"), "label": RELATION_LABEL.get(r.get("relation"), r.get("relation")),
                  "target_key": r.get("target_key"), "target_title": _title(ctx, rel, r.get("target_key")),
                  "evidence": r.get("evidence")} for r in p.get("relations") or []]
    law = {"item_id": item_id, "title": doc.get("title") or doc.get("document_key"),
           "document_key": doc.get("document_key"), "doc_type": doc.get("doc_type"), "doc_number": doc.get("doc_number"),
           "issuer": doc.get("issuer"), "issued_on": doc.get("issued_on"),
           "effective_from": doc.get("vbpl_effective_from"), "eff_status": doc.get("eff_status"),
           "source": {"name": "vbpl.vn" if p.get("source") == "vbpl" or vbpl else p.get("source"),
                      "url": SOURCE_URL.format(id=vbpl) if vbpl else None,
                      "verified": doc.get("source_verified"), "fetched_at": doc.get("fetched_at")},
           "applied_by": p.get("applied_by"),
           "relations": relations, "operations": ops,
           "provisions": {"added": counts.get("added", 0), "changed": counts.get("changed", 0),
                          "removed": counts.get("removed", 0), "total": len(diff), "items": items},
           "gates": [{"gate": g.get("gate"), "ok": g.get("ok"), "reason": g.get("reason")} for g in p.get("gates") or []]}
    affected = len({c.get("contract_id") for c in (p.get("impact") or {}).get("contracts") or []})
    return law, affected


def _pack(ctx: W05Context, item_id: str) -> dict:
    it = ctx.ws.get(item_id)
    p = it.payload
    label = p.get("concept_id")
    try:
        from rag.rules.loader import load_packs
        concept = load_packs([p["pack_id"]]).concepts.get(p.get("concept_id"))
        label = concept.label if concept is not None else label
    except Exception:  # noqa: BLE001 - gói không đọc được: hiện mã khái niệm
        pass
    proposal, current = p.get("proposal") or {}, p.get("current") or {}
    return {"item_id": item_id, "pack_id": p.get("pack_id"), "concept_id": p.get("concept_id"), "concept_label": label,
            "law_value": p.get("law_value"), "effective_from": p.get("effective_from") or proposal.get("valid_from"),
            "source_key": proposal.get("source") or p.get("doc_key"), "values_before": current.get("values"),
            "before_from": current.get("valid_from"), "before_source": current.get("source"),
            "values_after": proposal.get("values"), "auto": bool(p.get("auto")), "label": p.get("label")}


def release_changes(ctx: W05Context, release_id: str) -> dict[str, Any]:
    rel = ctx.releases.get(release_id)                       # KeyError -> 404
    parent = ctx.releases.get(rel.parent_release_id) if rel.parent_release_id else None
    kind = _kind(rel)
    old_packs = parent.packs if parent is not None else {}
    out: dict[str, Any] = {
        "release": {**_brief(rel), "reason": rel.reason, "actor": rel.actor}, "parent": _brief(parent), "kind": kind,
        "rolled_back_to": rel.rolled_back_to,
        "legal_changed": parent is not None and parent.legal_snapshot_id != rel.legal_snapshot_id,
        "packs_changed": [{"pack_id": k, "from": old_packs.get(k), "to": v} for k, v in sorted(rel.packs.items())
                          if parent is not None and old_packs.get(k) != v],
        "law": None, "pack": None, "contracts_affected": None}
    ref = rel.reason.split(":", 1)[1] if ":" in rel.reason else None
    if kind == "law" and ref:
        out["law"], out["contracts_affected"] = _law(ctx, rel, ref)
    elif kind == "pack" and ref:
        out["pack"] = _pack(ctx, ref)
    return out


__all__ = ["release_changes"]
