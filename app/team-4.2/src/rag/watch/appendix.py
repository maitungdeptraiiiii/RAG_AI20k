"""Bước 6 W05 (spec §5.6): soạn phụ lục sửa đổi hợp đồng theo luật mới — brief -> outline -> nháp -> kiểm tra ->
duyệt -> xuất bản. Phụ lục là NỘI DUNG SINH, không bao giờ được ghi vào kho hợp đồng như văn bản đã ký."""
from __future__ import annotations

from pathlib import Path

from rag.contracts.quantity import grounded
from rag.legal.structure import parse_structure
from rag.rules.loader import load_packs, packs_for_kind
from rag.watch import W05Context
from rag.watch.store import Item

AI_LABEL = "Nội dung do AI soạn — chưa duyệt"


def _law_quote(ctx: W05Context, doc_key: str | None, values: dict) -> dict | None:
    """Điều của văn bản nguồn có chứa giá trị luật mới (bằng chứng phía luật)."""
    if not doc_key:
        return None
    doc = ctx.snapshots.store().document(doc_key)
    if doc is None:
        return None
    text = Path(doc.raw_text_path).read_text(encoding="utf-8")
    numbers = [v.get("value") for v in values.values() if isinstance(v, dict) and v.get("value") is not None]
    for p in parse_structure(text, doc_key):
        if p.kind == "article" and numbers and all(grounded(n, p.text) for n in numbers):
            return {"pid": p.provision_id, "text": p.text[:1200]}
    return None


def create_brief(ctx: W05Context, impact: Item) -> Item | None:
    """Brief từ mục ảnh hưởng `action_needed`: mỗi rule chuyển sang vi phạm là một điểm cần sửa (người sửa được)."""
    contract = ctx.contracts().get(impact.contract_id)
    kind = impact.payload.get("document_kind") or (contract.facts or {}).get("document_kind") or "labor_contract"
    cat = load_packs(packs_for_kind(kind))
    after = {f"{r['concept_id']}/{r['rule_id']}": r for r in impact.payload.get("after_results") or []}
    sources = {t["rule_key"]: t["change"]["source_key"] for t in impact.payload["touches"]}
    points = []
    for d in impact.payload.get("diff") or []:
        if d["after"] != "FAIL" or d["before"] == "FAIL":
            continue
        r = after.get(d["rule_key"]) or {}
        concept = cat.concepts.get(r.get("concept_id") or d["rule_key"].split("/")[0])
        basis = [a["pid"] for a in (concept.anchors if concept else ()) if a.get("role") == "basis"]
        points.append({
            "rule_key": d["rule_key"], "label": concept.label if concept else d["rule_key"],
            "contract_facts": r.get("facts_used") or {}, "law_values": r.get("law_values") or {},
            "law_basis": basis, "law_source": sources.get(d["rule_key"]),
            "law_quote": _law_quote(ctx, sources.get(d["rule_key"]), r.get("law_values") or {}),
        })
    if not points:
        return None
    payload = {"brief": {"contract_id": contract.contract_id, "contract_name": contract.filename,
                         "check_day": impact.payload["check_day"], "points": points, "note": ""},
               "outline": None, "draft": None, "check": None, "impact_id": impact.item_id, "label": AI_LABEL,
               "document_kind": kind}
    return ctx.ws.create("amendment", "brief", f"Phụ lục sửa đổi: {contract.filename}", payload, actor="system",
                         dedupe_key=f"amend:{impact.item_id}", release_id=impact.release_id,
                         contract_id=contract.contract_id)


__all__ = ["AI_LABEL", "create_brief"]
