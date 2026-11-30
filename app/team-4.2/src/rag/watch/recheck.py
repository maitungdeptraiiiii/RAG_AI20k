"""Bước 5 W05 (spec §5.5): soát lại hợp đồng bị ảnh hưởng tại ngày luật mới có hiệu lực, chỉ chạy rule trên dữ kiện
đã lưu (`rules_only`, không gọi LLM), so với kết quả đã lưu, phân loại:
- `action_needed`: rule bị chạm chuyển sang FAIL -> cảnh báo + brief phụ lục;
- `missing_facts`: rule bị chạm UNKNOWN vì thiếu dữ kiện -> cảnh báo + câu hỏi;
- `info`: căn cứ đổi nhưng kết quả không xấu đi -> chỉ ghi lại, không cảnh báo."""
from __future__ import annotations

import copy
from datetime import date
from typing import Any

from rag.bridge.check import check_contract, report_json
from rag.watch import W05Context
from rag.watch.store import Item, WorkflowStore

RECHECKABLE = ("open", "missing_facts", "action_needed", "info")


def _key(r: dict) -> str:
    return f"{r['concept_id']}/{r['rule_id']}"


def _rerun(ctx: W05Context, item: Item) -> tuple[Any, dict, dict]:
    c = ctx.contracts().get(item.contract_id)
    saved = c.concept_check or {}
    user = {**(saved.get("user_facts") or {}), **(item.payload.get("user_facts") or {})}
    kind = item.payload.get("document_kind") or (c.facts or {}).get("document_kind") or "labor_contract"
    day = date.fromisoformat(item.payload["check_day"])
    rep = report_json(check_contract(None, copy.deepcopy(c), at=ctx.ws.now(), rules_only=True, day=day,
                                     user_facts=user, document_kind=kind))
    return c, rep, user


def recheck_impact(ctx: W05Context, item_id: str, *, actor: str = "system", release_id: str | None = None) -> Item:
    """`release_id`: chuyển mục sang bản phát hành này (bản mới thay bản cũ mà luật của mục vẫn còn hiệu lực)."""
    item = ctx.ws.get(item_id)
    if item.kind != "impact" or item.state not in RECHECKABLE:
        raise ValueError(f"Mục {item_id} ({item.kind}/{item.state}) không soát lại được")
    contract, rep, _ = _rerun(ctx, item)
    touched = {t["rule_key"] for t in item.payload["touches"]}
    saved = ((contract.concept_check or {}).get("result") or {}).get("report", {}).get("results") or []
    before = {_key(r): r for r in saved if _key(r) in touched}
    after = {_key(r): r for r in rep["results"] if _key(r) in touched}
    diff = [{"rule_key": k, "before": (before.get(k) or {}).get("status"), "after": (after.get(k) or {}).get("status"),
             "law_before": (before.get(k) or {}).get("law_values"), "law_after": (after.get(k) or {}).get("law_values"),
             "missing_facts": list((after.get(k) or {}).get("missing_facts") or [])}
            for k in sorted(touched) if k in before or k in after]
    failing = [d for d in diff if d["after"] == "FAIL" and d["before"] != "FAIL"]
    missing = sorted({f for d in diff if d["after"] == "UNKNOWN" for f in d["missing_facts"]})
    questions = [q for q in rep.get("questions") or [] if isinstance(q, dict) and q.get("fact") in missing]
    state = "action_needed" if failing else "missing_facts" if missing else "info"
    payload = {**item.payload, "diff": diff, "questions": questions,
               "after_results": [after[k] for k in sorted(after)], "checked_release": ctx.releases.current().release_id}
    item = ctx.ws.transition(item_id, state, actor=actor, action="recheck", payload=payload,
                             reason=f"{len(failing)} quy định chuyển sang vi phạm" if failing else None,
                             release_id=release_id)
    rel = item.release_id or ctx.releases.current().release_id
    if failing:
        from rag.watch.appendix import create_brief
        for d in failing:
            ctx.ws.add_alert(rel, item.contract_id, d["rule_key"], "action",
                             f"{contract.filename}: {d['rule_key']} chuyển từ {d['before']} sang VI PHẠM theo luật mới",
                             item_id)
        create_brief(ctx, item)
    elif missing:
        ctx.ws.add_alert(rel, item.contract_id, ",".join(missing), "missing_facts",
                         f"{contract.filename}: cần thêm dữ kiện ({', '.join(missing)}) để soát theo luật mới", item_id)
    return item


def answer_missing(ctx: W05Context, item_id: str, *, actor: str, answers: dict) -> Item:
    item = ctx.ws.get(item_id)
    if item.state not in RECHECKABLE:
        raise ValueError(f"Mục {item_id} đang {item.state}")
    payload = {**item.payload, "user_facts": {**(item.payload.get("user_facts") or {}), **answers}}
    ctx.ws.transition(item_id, item.state if item.state != "open" else "missing_facts", actor=actor,
                      action="answer", payload=payload)
    return recheck_impact(ctx, item_id, actor=actor)


def recheck_all(ctx: W05Context, release_id: str, *, move_to: str | None = None) -> dict[str, int]:
    """Soát lại từng mục; một mục lỗi không chặn các mục khác (review I5). Hợp đồng đã bị xóa -> mục `stale`."""
    counts: dict[str, int] = {}
    for it in ctx.ws.list(kind="impact", states=RECHECKABLE, release_id=release_id):
        try:
            state = recheck_impact(ctx, it.item_id, release_id=move_to).state
        except KeyError:
            ctx.ws.transition(it.item_id, "stale", actor="system", action="supersede",
                              reason=f"Hợp đồng {it.contract_id} không còn trong kho", release_id=move_to)
            state = "stale"
        except Exception as exc:  # noqa: BLE001 — ghi lại, soát tiếp mục sau
            counts.setdefault("errors", 0)
            counts["errors"] += 1
            ctx.ws.record_metric("w05.recheck_errors", 1, {"item": it.item_id, "error": type(exc).__name__})
            continue
        counts[state] = counts.get(state, 0) + 1
    return counts


def mark_stale(ws: WorkflowStore, release_id: str) -> int:
    """Mục ảnh hưởng của bản phát hành khác `release_id` -> stale (bản phát hành mới đã thay)."""
    n = 0
    for it in ws.list(kind="impact", states=RECHECKABLE):
        if it.release_id != release_id:
            ws.transition(it.item_id, "stale", actor="system", action="supersede",
                          reason=f"Bản phát hành {release_id} đã thay")
            n += 1
    return n


__all__ = ["answer_missing", "mark_stale", "recheck_all", "recheck_impact"]
