"""Hợp đồng bị luật mới ảnh hưởng, trình bày cho chủ hợp đồng (User): mỗi mục `impact` đang mở thành chuỗi
điều luật bị đổi -> khái niệm (concept) neo vào điều đó / lấy giá trị từ văn bản đó -> điều khoản trong hợp đồng.

Chỉ đọc: không tạo / đổi mục nào. Mọi dữ liệu đã có sẵn: `touches` (do `impact.compute_impact` ghi), kết quả soát
đã lưu của hợp đồng (bằng chứng `uid` + trích dẫn) và kết quả soát lại (`diff`, do `recheck` ghi)."""
from __future__ import annotations

from typing import Any

from rag.legal.keys import parse_provision_id
from rag.watch import W05Context
from rag.watch.impact import _base, _catalog_for_kind, pid_related
from rag.watch.store import Item

LIVE = ("open", "action_needed", "missing_facts", "info")
STATUS_LABEL = {
    "open": "Có thể bị ảnh hưởng",
    "action_needed": "Cần sửa hợp đồng",
    "missing_facts": "Cần bổ sung thông tin",
    "info": "Đã soát lại, không bất lợi",
}
_ORDER = {"action_needed": 0, "missing_facts": 1, "open": 2, "info": 3}


def provision_label(pid: str | None) -> str:
    """"Điều 5 khoản 2 điểm a"; None (cả văn bản) -> "Toàn văn bản"."""
    if not pid:
        return "Toàn văn bản"
    try:
        _, addr, kind = parse_provision_id(pid)
    except (ValueError, IndexError):
        return pid
    parts = [f"Điều {addr.article}"]
    if addr.clause:
        parts.append(f"khoản {addr.clause}")
    if addr.point:
        parts.append(f"điểm {addr.point}")
    suffix = {"article_title": " (tên điều)", "clause_lead_in": " (phần dẫn)"}.get(kind, "")
    return " ".join(parts) + suffix


def change_label(kind: str) -> str:
    if kind in ("THAY_THE",):
        return "Bị thay thế bởi văn bản mới"
    if kind in ("BAI_BO", "REPEAL_DOCUMENT") or kind.startswith("DELETE_"):
        return "Bị bãi bỏ"
    if kind.startswith("INSERT_"):
        return "Được bổ sung"
    if kind.startswith(("REPLACE_", "AMEND_")):
        return "Được sửa đổi"
    return "Nội dung thay đổi"


def _title(store, key: str | None) -> str | None:
    if not key:
        return None
    doc = store.document(_base(key)) if store is not None else None
    return doc.title if doc is not None else key


def _results(contract) -> dict[str, dict]:
    saved = ((contract.concept_check or {}).get("result") or {}).get("report", {}).get("results") or []
    return {f"{r['concept_id']}/{r['rule_id']}": r for r in saved}


def _fact_sources(contract) -> dict[str, str]:
    """Tên dữ kiện -> uid điều khoản hợp đồng đã trích ra dữ kiện đó (thao tác dữ kiện đang hiệu lực trong oplog)."""
    oplog = getattr(contract, "oplog", None)
    if oplog is None:
        return {}
    out: dict[str, str] = {}
    for op in oplog.active():
        content = op.content or {}
        if content.get("kind") == "fact" and content.get("name") and op.source_uid:
            out[content["name"]] = op.source_uid
    return out


def impact_view(ctx: W05Context, item: Item, *, store=None, cache: dict | None = None) -> dict[str, Any]:
    cache = {} if cache is None else cache
    contract = ctx.contracts().get(item.contract_id)
    kind = item.payload.get("document_kind") or (contract.facts or {}).get("document_kind") or "labor_contract"
    catalog = _catalog_for_kind(kind, cache)
    saved = _results(contract)
    after = {f"{r['concept_id']}/{r['rule_id']}": r for r in item.payload.get("after_results") or []}
    diff = {d["rule_key"]: d for d in item.payload.get("diff") or []}
    units = {u.uid: u for u in getattr(contract, "units", None) or []}
    unit_label = {uid: u.label for uid, u in units.items()}
    fact_source = _fact_sources(contract)

    concepts: dict[str, dict] = {}
    for t in item.payload.get("touches") or []:
        cid, rkey, ch = t["concept_id"], t["rule_key"], t["change"]
        concept = catalog.concepts.get(cid) if catalog is not None else None
        entry = concepts.setdefault(cid, {
            "concept_id": cid, "label": concept.label if concept is not None else cid,
            "describe": concept.describe if concept is not None else "",
            "law_changes": [], "rules": [], "contract_clauses": [], "facts_used": []})
        anchor = None
        if t["via"] == "anchor" and concept is not None:
            anchor = next((a["pid"] for a in concept.anchors if a.get("pid") and _base(a["pid"]) == ch["document_key"]
                           and (ch["pid"] is None or pid_related(ch["pid"], a["pid"]))), None)
        law = {"document_key": ch["document_key"], "document_title": _title(store, ch["document_key"]),
               "pid": ch["pid"], "provision": provision_label(ch["pid"]), "change": ch["kind"],
               "change_label": change_label(ch["kind"]), "effective_from": ch["effective_from"],
               "source_key": ch["source_key"], "source_title": _title(store, ch["source_key"]),
               "via": t["via"], "anchor": anchor, "anchor_label": provision_label(anchor) if anchor else None,
               "law_value": t.get("law_value")}
        if law not in entry["law_changes"]:
            entry["law_changes"].append(law)
        d = diff.get(rkey) or {}
        before_res = saved.get(rkey) or {}
        rule = {"rule_key": rkey, "rule_id": t["rule_id"],
                "before": d.get("before", before_res.get("status")), "after": d.get("after"),
                "law_before": d.get("law_before", before_res.get("law_values")), "law_after": d.get("law_after"),
                "missing_facts": d.get("missing_facts") or []}
        if all(r["rule_key"] != rkey for r in entry["rules"]):
            entry["rules"].append(rule)
        for res in (after.get(rkey), before_res):
            for e in (res or {}).get("evidence") or []:
                if e.get("quote") and all(c["uid"] != e.get("uid") for c in entry["contract_clauses"]):
                    entry["contract_clauses"].append({"uid": e.get("uid"), "label": unit_label.get(e.get("uid")),
                                                      "quote": e["quote"]})
        for res in (after.get(rkey), before_res):       # sau trích dẫn: trích dẫn của bước gắn nhãn được ưu tiên
            for name, v in ((res or {}).get("facts_used") or {}).items():
                if isinstance(v, dict) and all(f["name"] != name for f in entry["facts_used"]):
                    uid = v.get("uid") or fact_source.get(name)
                    entry["facts_used"].append({"name": name, "value": v.get("value"), "unit": v.get("unit"),
                                                "uid": uid, "label": unit_label.get(uid)})
                    # không có trích dẫn của bước gắn nhãn: điều khoản là nơi dữ kiện được trích ra
                    if uid in units and all(c["uid"] != uid for c in entry["contract_clauses"]):
                        entry["contract_clauses"].append({"uid": uid, "label": unit_label.get(uid), "fact": name,
                                                          "quote": units[uid].text})

    return {"item_id": item.item_id, "contract_id": item.contract_id, "filename": contract.filename,
            "state": item.state, "status_label": STATUS_LABEL.get(item.state, item.state),
            "release_id": item.release_id, "updated_at": item.updated_at.isoformat(),
            "check_day": item.payload.get("check_day"),
            "questions": item.payload.get("questions") or [],
            "concepts": list(concepts.values())}


def impacts_for(ctx: W05Context, owner_of, username: str, role: str) -> list[dict]:
    """Mục ảnh hưởng đang mở; User chỉ thấy hợp đồng mình là chủ, Admin thấy tất cả. Nặng nhất xếp trước."""
    items = ctx.ws.list(kind="impact", states=LIVE)
    if role != "admin":
        items = [i for i in items if i.contract_id and owner_of(i.contract_id) == username]
    try:
        store = ctx.snapshots.store(ctx.releases.current().legal_snapshot_id)
    except Exception:  # noqa: BLE001 - không đọc được kho: vẫn trả mục, tên văn bản hiện bằng mã
        store = None
    cache: dict = {}
    out = []
    for it in items:
        try:
            out.append(impact_view(ctx, it, store=store, cache=cache))
        except Exception:  # noqa: BLE001 - hợp đồng đã xóa / hỏng: bỏ mục, không làm hỏng cả danh sách
            continue
    return sorted(out, key=lambda r: (_ORDER.get(r["state"], 9), r["filename"] or ""))


__all__ = ["LIVE", "STATUS_LABEL", "change_label", "impact_view", "impacts_for", "provision_label"]
