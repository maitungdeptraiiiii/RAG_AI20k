"""Bước 6 W05 (spec §5.6): soạn phụ lục sửa đổi hợp đồng theo luật mới — brief -> outline -> nháp -> kiểm tra ->
duyệt -> xuất bản. Phụ lục là NỘI DUNG SINH, không bao giờ được ghi vào kho hợp đồng như văn bản đã ký.

Người sửa được brief, outline, nháp. Sửa một bước xóa mọi bước sau (phải làm lại); sửa sau khi đã duyệt phải duyệt lại.
Kiểm tra: ghép nháp vào BẢN SAO hợp đồng trong bộ nhớ (luồng "Bổ sung văn bản"), trích dữ kiện phụ lục, chạy rule tại
ngày luật mới có hiệu lực: đạt khi mọi vi phạm của brief hết và không có vi phạm mới."""
from __future__ import annotations

import copy
import secrets
from datetime import date
from pathlib import Path

from rag.bridge.check import check_contract, report_json
from rag.contracts.amendments import find_amendments
from rag.contracts.doc import PageText
from rag.contracts.facts import extract_part_facts
from rag.contracts.llm_json import ContractAIError, ask_json, quote_ok
from rag.contracts.quantity import grounded
from rag.contracts.versions import append_appendix, copy_for_version, reopen_changed_fields
from rag.legal.structure import parse_structure
from rag.rules.loader import load_packs, packs_for_kind
from rag.watch import W05Context
from rag.watch.llm import metered
from rag.watch.store import Item, WorkflowStore

AI_LABEL = "Nội dung do AI soạn — chưa duyệt"
OUTLINE_PROMPT = "w05-appendix-outline-1"
DRAFT_PROMPT = "w05-appendix-draft-1"

_OUTLINE_SYSTEM = """Bạn lập DÀN Ý một phụ lục sửa đổi hợp đồng để hợp đồng phù hợp quy định pháp luật mới.
"brief.points": mỗi điểm là một quy định hợp đồng đang vi phạm theo luật mới (rule_key, dữ kiện hợp đồng, giá trị luật,
trích luật). "brief.note": yêu cầu thêm của người dùng. "contract_text": nội dung hợp đồng hiện tại.
Trả {"items": [{"clause_ref": "<Điều/khoản của hợp đồng cần sửa>", "change": "<sửa thành gì, ngắn gọn>",
"rule_key": "<rule_key của điểm tương ứng>"}]}. Chỉ sửa điều khoản liên quan tới các điểm; không thêm nội dung khác."""

_DRAFT_SYSTEM = """Bạn viết PHỤ LỤC SỬA ĐỔI hợp đồng tiếng Việt theo đúng dàn ý "outline" (không thêm, không bớt mục).
Mỗi điều của phụ lục mở đầu đúng dạng "Sửa đổi Điều <số> Hợp đồng lao động như sau: <nội dung mới>" (thay "Hợp đồng
lao động" bằng tên loại hợp đồng nếu khác) để hệ thống nhận ra điều khoản bị sửa. Mỗi điều phải có trích dẫn:
{"kind": "contract", "ref": "Điều ...", "quote": "<nguyên văn câu hợp đồng bị sửa>"} và
{"kind": "law", "ref": "<tên văn bản luật>", "quote": "<nguyên văn đoạn luật làm căn cứ, lấy trong law_quotes>"}.
Trả {"title": "...", "articles": [{"text": "...", "citations": [...]}]}. Không ghi tên, số giấy tờ của các bên."""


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


def _old_law_quote(ctx: W05Context, change: dict | None, old_values: dict) -> dict | None:
    """Bằng chứng phía luật CŨ: sửa một điều khoản -> phiên bản điều khoản đó ngay trước ngày sửa; thay cả văn bản ->
    Điều của văn bản cũ chứa giá trị cũ."""
    if not change:
        return None
    if change.get("pid"):
        eff = date.fromisoformat(change["effective_from"]) if change.get("effective_from") else None
        history = [v for v in ctx.snapshots.store().provision_history(change["pid"])
                   if eff is None or v.valid_from < eff]
        if history:
            last = max(history, key=lambda v: v.valid_from)
            return {"pid": last.provision_id, "text": last.text[:1200]}
        return None
    return _law_quote(ctx, change.get("document_key"), old_values)


def create_brief(ctx: W05Context, impact: Item) -> Item | None:
    """Brief từ mục ảnh hưởng `action_needed`: mỗi rule chuyển sang vi phạm là một điểm cần sửa (người sửa được)."""
    contract = ctx.contracts().get(impact.contract_id)
    kind = impact.payload.get("document_kind") or (contract.facts or {}).get("document_kind") or "labor_contract"
    cat = load_packs(packs_for_kind(kind))
    after = {f"{r['concept_id']}/{r['rule_id']}": r for r in impact.payload.get("after_results") or []}
    sources = {t["rule_key"]: t["change"]["source_key"] for t in impact.payload["touches"]}
    changes = {t["rule_key"]: t["change"] for t in impact.payload["touches"]}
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
            "law_values_old": d.get("law_before") or {},
            "law_quote_old": _old_law_quote(ctx, changes.get(d["rule_key"]), d.get("law_before") or {}),
        })
    if not points:
        return None
    payload = {"brief": {"contract_id": contract.contract_id, "contract_name": contract.filename,
                         "check_day": impact.payload["check_day"], "points": points, "note": ""},
               "outline": None, "draft": None, "check": None, "impact_id": impact.item_id, "label": AI_LABEL,
               "document_kind": kind, "user_facts": impact.payload.get("user_facts") or {}}
    return ctx.ws.create("amendment", "brief", f"Phụ lục sửa đổi: {contract.filename}", payload, actor="system",
                         dedupe_key=f"amend:{impact.item_id}", release_id=impact.release_id,
                         contract_id=contract.contract_id)


# --- sửa từng bước -----------------------------------------------------------------------

def _brief_keys(item: Item) -> set[str]:
    return {p["rule_key"] for p in item.payload["brief"]["points"]}


def _validate_outline(item: Item, outline: dict) -> None:
    items = outline.get("items") if isinstance(outline, dict) else None
    if not items:
        raise ValueError("Dàn ý cần ít nhất một mục")
    keys = _brief_keys(item)
    for x in items:
        if not str(x.get("clause_ref") or "").strip() or not str(x.get("change") or "").strip():
            raise ValueError("Mỗi mục dàn ý cần điều khoản hợp đồng và nội dung sửa")
        if x.get("rule_key") not in keys:
            raise ValueError(f"Mục dàn ý gắn quy định {x.get('rule_key')!r} không có trong brief")


def edit_brief(ws: WorkflowStore, item_id: str, *, actor: str, brief: dict, expected_version: int) -> Item:
    item = ws.get(item_id)
    if not brief.get("points"):
        raise ValueError("Brief cần ít nhất một điểm cần sửa")
    old = {p["rule_key"] for p in item.payload["brief"]["points"]}
    if not {p.get("rule_key") for p in brief["points"]} <= old:
        raise ValueError("Chỉ được bỏ bớt hoặc sửa điểm đã có, không thêm quy định mới vào brief")
    payload = {**item.payload, "brief": brief, "outline": None, "draft": None, "check": None, "label": AI_LABEL}
    return ws.transition(item_id, "brief", actor=actor, action="edit", payload=payload,
                         expected_version=expected_version)


def edit_outline(ws: WorkflowStore, item_id: str, *, actor: str, outline: dict, expected_version: int) -> Item:
    item = ws.get(item_id)
    _validate_outline(item, outline)
    payload = {**item.payload, "outline": outline, "draft": None, "check": None, "label": AI_LABEL}
    return ws.transition(item_id, "outline", actor=actor, action="edit", payload=payload,
                         expected_version=expected_version)


def edit_draft(ctx: W05Context, item_id: str, *, actor: str, draft: dict, expected_version: int) -> Item:
    ws = ctx.ws
    item = ws.get(item_id)
    if item.payload.get("outline") is None:
        raise ValueError("Chưa có dàn ý")
    if not draft.get("articles"):
        raise ValueError("Phụ lục cần ít nhất một điều")
    payload = {**item.payload, "draft": _cite_check(ctx, item, draft), "check": None,
               "label": AI_LABEL}
    return ws.transition(item_id, "draft", actor=actor, action="edit", payload=payload,
                         expected_version=expected_version)


def reject_amendment(ws: WorkflowStore, item_id: str, *, actor: str, reason: str) -> Item:
    return ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason)


# --- LLM: dàn ý, nháp ----------------------------------------------------------------------

def _contract_text(ctx: W05Context, item: Item) -> str:
    return ctx.contracts().get(item.contract_id).text


def propose_outline(ctx: W05Context, item_id: str, *, actor: str) -> Item:
    item = ctx.ws.get(item_id)
    if item.state not in ("brief", "outline"):
        raise ValueError(f"Chỉ lập dàn ý khi đang ở brief/outline (đang {item.state})")
    c = ctx.contracts().get(item.contract_id)
    out = ask_json(metered(ctx.llm_factory(), ctx.ws, "outline"), _OUTLINE_SYSTEM,
                   {"brief": item.payload["brief"], "contract_text": c.text[:20000]}, c.mask_state)
    outline = {"items": [{k: x.get(k) for k in ("clause_ref", "change", "rule_key")} for x in out.get("items") or []],
               "prompt_version": OUTLINE_PROMPT}
    try:
        _validate_outline(item, outline)
    except ValueError as e:
        raise ContractAIError(f"AI lập dàn ý không hợp lệ ({e}) — hãy thử lại hoặc tự viết dàn ý") from e
    payload = {**item.payload, "outline": outline, "draft": None, "check": None, "label": AI_LABEL}
    return ctx.ws.transition(item_id, "outline", actor=actor, action="propose_outline", payload=payload,
                             expected_version=item.content_version)   # người sửa trong lúc LLM chạy -> 409


def _law_sources(item: Item) -> list[str]:
    return [p["law_quote"]["text"] for p in item.payload["brief"]["points"] if p.get("law_quote")]


def _cite_check(ctx: W05Context, item: Item, draft: dict) -> dict:
    """Đánh dấu điều thiếu trích dẫn hợp lệ: cần ≥1 trích hợp đồng có nguyên văn trong hợp đồng và ≥1 trích luật có
    nguyên văn trong đoạn luật của brief."""
    contract_text = _contract_text(ctx, item)
    laws = _law_sources(item)
    articles = []
    for a in draft.get("articles") or []:
        cites = a.get("citations") or []
        ok_contract = any(c.get("kind") == "contract" and quote_ok(contract_text, c.get("quote") or "") for c in cites)
        ok_law = any(c.get("kind") == "law" and any(quote_ok(src, c.get("quote") or "") for src in laws)
                     for c in cites)
        articles.append({**a, "uncited": not (ok_contract and ok_law)})
    return {**draft, "articles": articles}


def write_draft(ctx: W05Context, item_id: str, *, actor: str) -> Item:
    item = ctx.ws.get(item_id)
    if item.state not in ("outline", "draft") or not item.payload.get("outline"):
        raise ValueError("Cần dàn ý đã lập trước khi viết nháp")
    c = ctx.contracts().get(item.contract_id)
    payload_in = {"brief": item.payload["brief"], "outline": item.payload["outline"],
                  "law_quotes": _law_sources(item), "contract_text": c.text[:20000]}
    out = ask_json(metered(ctx.llm_factory(), ctx.ws, "draft"), _DRAFT_SYSTEM, payload_in, c.mask_state)
    draft = {"title": str(out.get("title") or "PHỤ LỤC HỢP ĐỒNG"), "prompt_version": DRAFT_PROMPT,
             "articles": [{"text": str(a.get("text") or ""), "citations": list(a.get("citations") or [])}
                          for a in out.get("articles") or [] if str(a.get("text") or "").strip()]}
    if not draft["articles"]:
        raise ContractAIError("AI không viết được điều nào — hãy thử lại")
    draft = _cite_check(ctx, item, draft)
    uncited = sum(a["uncited"] for a in draft["articles"])
    if uncited:
        ctx.ws.record_metric("appendix.uncited", uncited, {"item": item_id})
    payload = {**item.payload, "draft": draft, "check": None, "label": AI_LABEL}
    return ctx.ws.transition(item_id, "draft", actor=actor, action="write_draft", payload=payload,
                             expected_version=item.content_version)   # người sửa trong lúc LLM chạy -> 409


# --- kiểm tra -------------------------------------------------------------------------------

def render_text(draft: dict, effective: date) -> str:
    """Văn bản phụ lục để ghép vào hợp đồng: tiêu đề, câu hiệu lực (ngày luật mới áp dụng), các điều."""
    lines = [draft["title"], f"Phụ lục này có hiệu lực kể từ ngày {effective.day:02d} tháng {effective.month:02d} "
                             f"năm {effective.year}."]
    lines += [f"Điều {i}. {a['text']}" for i, a in enumerate(draft["articles"], start=1)]
    return "\n".join(lines) + "\n"


def _fails(results: list[dict]) -> set[str]:
    return {f"{r['concept_id']}/{r['rule_id']}" + (f"@{r['object']}" if r.get("object") else "")
            for r in results if r.get("status") == "FAIL"}


def verdict(before: list[dict], after: list[dict], wanted: set[str], amended: list[str],
            uncited: list[int] = ()) -> dict:
    """Đạt khi: phụ lục sửa được ít nhất một điều khoản (nhận ra cạnh sửa đổi), mọi quy định của brief không còn FAIL
    và không UNKNOWN (mâu thuẫn / thiếu dữ kiện = chưa chứng minh được), không có FAIL mới so với trước, và mọi điều
    của phụ lục có trích dẫn hợp lệ (`uncited`: số thứ tự điều thiếu)."""
    def key(r: dict) -> str:
        return f"{r['concept_id']}/{r['rule_id']}"
    still = sorted(k for k in _fails(after) if k.split("@")[0] in wanted)
    unresolved = sorted({key(r) for r in after if r.get("status") == "UNKNOWN" and key(r) in wanted})
    new_fail = sorted(_fails(after) - _fails(before))
    return {"passed": not still and not new_fail and not unresolved and bool(amended) and not uncited,
            "still_failing": still, "unresolved": unresolved, "new_failures": new_fail,
            "amended_units": list(amended), "uncited": list(uncited)}


def check_draft(ctx: W05Context, item_id: str, *, actor: str = "system") -> Item:
    item = ctx.ws.get(item_id)
    if item.state != "draft" or not item.payload.get("draft"):
        raise ValueError("Chỉ kiểm tra khi đang có nháp")
    p = item.payload
    parent = ctx.contracts().get(item.contract_id)
    kind = p.get("document_kind") or "labor_contract"
    day = date.fromisoformat(p["brief"]["check_day"])
    user = {**((parent.concept_check or {}).get("user_facts") or {}), **(p.get("user_facts") or {})}
    now = ctx.ws.now()
    llm = metered(ctx.llm_factory(), ctx.ws, "appendix_check")
    before = report_json(check_contract(None, copy.deepcopy(parent), at=now, rules_only=True, day=day,
                                        user_facts=user, document_kind=kind))["results"]
    tmp = copy_for_version(parent, f"w05tmp{secrets.token_hex(8)}", now)      # chỉ trong bộ nhớ, không ghi kho
    text = render_text(p["draft"], day)
    part = append_appendix(tmp, [PageText(None, text)], text.encode("utf-8"), p["draft"]["title"], now)
    cat = load_packs(packs_for_kind(kind))
    changed = extract_part_facts(llm, tmp, part, extra_fields=cat.context.extract_fields)
    reopen_changed_fields(tmp, changed)
    new_units = [u.uid for u in tmp.units if u.uid.startswith(f"{part}.")]
    amended = [a.dst_uid for a in find_amendments(tmp.doc) if a.src_uid.startswith(f"{part}.")]
    after = report_json(check_contract(llm, tmp, at=now, document_kind=kind, only_units=new_units, day=day,
                                       user_facts=user))["results"]
    uncited = [i for i, a in enumerate(p["draft"]["articles"], start=1) if a.get("uncited")]
    result = {**verdict(before, after, _brief_keys(item), amended, uncited),
              "checked_day": day.isoformat(), "changed_fields": list(changed)}
    state = "checked" if result["passed"] else "draft"
    return ctx.ws.transition(item_id, state, actor=actor, action="check", payload={**p, "check": result},
                             expected_version=item.content_version,
                             reason=None if result["passed"] else "Kiểm tra chưa đạt")


# --- duyệt, xuất bản -----------------------------------------------------------------------

def approve_amendment(ws: WorkflowStore, item_id: str, *, actor: str, note: str) -> Item:
    item = ws.get(item_id)
    if item.state != "checked":
        from rag.watch.store import InvalidTransition
        raise InvalidTransition("Chỉ duyệt được phụ lục đã qua kiểm tra")
    when = ws.now()
    label = f"Nội dung do AI soạn, đã duyệt bởi {actor} ngày {when.strftime('%d/%m/%Y')}"
    payload = {**item.payload, "approved_by": actor, "approved_at": when.isoformat(), "label": label}
    return ws.transition(item_id, "approved", actor=actor, action="approve", reason=note, payload=payload)


def publish_amendment(ws: WorkflowStore, item_id: str, *, actor: str) -> Item:
    """Xuất bản phụ lục đã duyệt (ghi audit người xuất bản). Chưa duyệt -> InvalidTransition."""
    if ws.get(item_id).state != "approved":
        from rag.watch.store import InvalidTransition
        raise InvalidTransition("Phụ lục chưa được duyệt — không xuất bản")
    return ws.transition(item_id, "published", actor=actor, action="publish")


def render_amendment(ws: WorkflowStore, item_id: str) -> tuple[str, bytes]:
    """File .md của phụ lục ĐÃ XUẤT BẢN (chỉ đọc, không đổi trạng thái). Chưa xuất bản -> InvalidTransition."""
    item = ws.get(item_id)
    if item.state != "published":
        from rag.watch.store import InvalidTransition
        raise InvalidTransition("Phụ lục chưa được xuất bản — chưa có file")
    p = item.payload
    d = p["draft"]
    lines = [f"> {p['label']}", "", f"# {d['title']}", "",
             f"Hợp đồng: {p['brief']['contract_name']} · áp dụng từ ngày {p['brief']['check_day']}", ""]
    for i, a in enumerate(d["articles"], start=1):
        lines += [f"**Điều {i}.** {a['text']}", ""]
    lines += ["## Trích dẫn", ""]
    for i, a in enumerate(d["articles"], start=1):
        for c in a.get("citations") or []:
            kind = "Hợp đồng" if c.get("kind") == "contract" else "Luật"
            lines.append(f"- Điều {i} — {kind}, {c.get('ref')}: “{c.get('quote')}”")
    name = f"phu-luc-{item.contract_id}-{item_id}.md"
    return name, ("\n".join(lines) + "\n").encode("utf-8")


__all__ = ["AI_LABEL", "verdict", "approve_amendment", "check_draft", "create_brief", "edit_brief", "edit_draft", "edit_outline",
           "propose_outline", "publish_amendment", "reject_amendment", "render_amendment", "render_text", "write_draft"]
