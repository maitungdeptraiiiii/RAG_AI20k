"""W05 Task 11: brief -> outline -> nháp -> kiểm tra (ghép phụ lục trong bộ nhớ, chạy lại rule) -> duyệt -> xuất bản."""
import json
from datetime import date, datetime, timezone

import pytest

from rag.bridge.facts_map import fact_ops
from rag.contracts.doc import PageText
from rag.contracts.models import Contract
from rag.contracts.store import ContractStore
from rag.contracts.structure import parse_contract, to_contract_units
from rag.rules.loader import load_packs, use_packs_root
from rag.watch import W05Context
from rag.watch.appendix import (approve_amendment, check_draft, edit_brief, edit_draft, edit_outline, propose_outline,
                                publish_amendment, reject_amendment, render_amendment, verdict,
                                write_draft)
from rag.watch.gates import GateConfig
from rag.watch.impact import Change, Touch
from rag.watch.recheck import recheck_impact
from rag.watch.releases import ReleaseManager
from rag.watch.store import InvalidTransition, WorkflowStore
from tests.w05_helpers import make_manager, result

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
WAGE = ("wage.minimum_regional", "r1")
RULE_KEY = "wage.minimum_regional/r1"
TEXT = ("HỢP ĐỒNG LAO ĐỘNG\n"
        "Điều 1. Thời hạn hợp đồng: 36 tháng kể từ ngày 01 tháng 6 năm 2025.\n"
        "Điều 2. Mức lương chính: 5.000.000 đồng/tháng.\n")
TOUCH = Touch(*WAGE, "value_source",
              Change("nghi-dinh:74/2024/NĐ-CP", None, "THAY_THE", date(2026, 1, 1), "nghi-dinh:293/2025/NĐ-CP"),
              "min_wage")


def labor_contract(cid: str) -> Contract:
    pages = [PageText(1, TEXT)]
    doc = parse_contract(pages)
    units = to_contract_units(doc)
    uid_term = next(u.uid for u in units if "Thời hạn" in u.text)
    uid_salary = next(u.uid for u in units if "Mức lương" in u.text)
    facts = {"candidates": {"term": [{"value": "36 tháng", "unit": uid_term, "quote": "36 tháng"}],
                            "labor_kind": [{"value": "Hợp đồng lao động xác định thời hạn", "unit": uid_term,
                                            "quote": "Thời hạn hợp đồng: 36 tháng"}],
                            "salary": [{"value": "5.000.000 đồng/tháng", "unit": uid_salary,
                                        "quote": "5.000.000 đồng/tháng"}]},
             "document_kind": "labor_contract"}
    c = Contract(cid, f"{cid}.txt", True, NOW, TEXT, list(units), len(units), facts=facts, sign_date=date(2025, 6, 1),
                 page_texts=list(pages), doc=doc, file_checksum="x")
    for op in fact_ops(c.facts, cid, at=NOW, ctx=load_packs(["labor"]).context):
        c.oplog.add(op)
    c.concept_check = {"checked_at": NOW.isoformat(), "facts_sig": "x", "user_facts": {"wage_region": "I"},
                       "result": {"report": {"results": [result(*WAGE, "PASS", law_values={
                           "min_wage": {"value": 4960000, "unit": "vnd"}})]}}}
    return c


class ScriptedLLM:
    """Trả lời theo payload: outline / nháp / trích dữ kiện phụ lục / gán khái niệm (không gán gì)."""

    def __init__(self, new_salary="5.400.000 đồng/tháng", cite_law="5.310.000"):
        self.new_salary, self.cite_law, self.calls = new_salary, cite_law, []

    def complete(self, system, user):
        p = json.loads(user)
        self.calls.append(sorted(p))
        if "fields_wanted" in p:
            for u in p["units"]:
                if "đồng/tháng" in u["text"]:
                    quote = u["text"].strip()                                     # mô hình thật trích cả câu
                    return json.dumps({"fields": {"salary": {"value": self.new_salary, "unit": u["uid"],
                                                             "quote": quote}}}, ensure_ascii=False)
            return json.dumps({"fields": {}})
        if "outline" in p and "brief" in p:
            return json.dumps({"title": "PHỤ LỤC HỢP ĐỒNG LAO ĐỘNG SỐ 01", "articles": [
                {"text": f"Sửa đổi Điều 2 Hợp đồng lao động như sau: Mức lương chính: {self.new_salary}.",
                 "citations": [{"kind": "contract", "ref": "Điều 2", "quote": "Mức lương chính: 5.000.000 đồng/tháng"},
                               {"kind": "law", "ref": "Nghị định 293/2025/NĐ-CP", "quote": self.cite_law}]}]},
                ensure_ascii=False)
        if "brief" in p:
            return json.dumps({"items": [{"clause_ref": "Điều 2", "change": "Nâng mức lương chính lên tối thiểu vùng I",
                                          "rule_key": RULE_KEY}]}, ensure_ascii=False)
        return json.dumps({"items": []})


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    store = ContractStore(tmp_path / "contracts")
    llm = ScriptedLLM()
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws), w05, GateConfig("t", "network", 3, 2), [],
                   llm_factory=lambda: llm, contracts=lambda: store)
    c.llm = llm
    c.releases.current()
    monkeypatch.setattr("rag.watch.appendix._law_quote", lambda ctx, key, values: {
        "pid": "nghi-dinh:293/2025/NĐ-CP#d3", "text": "Vùng I\n5.310.000\n25.500"})
    store.add(labor_contract("demo-low"), original=TEXT.encode(), suffix=".txt")
    imp = ws.create("impact", "open", "demo-low", {"touches": [TOUCH.to_json()], "check_day": "2026-01-01",
                                                   "term_unknown": False, "document_kind": "labor_contract"},
                    actor="system", release_id="r-0001", contract_id="demo-low")
    assert recheck_impact(c, imp.item_id).state == "action_needed"
    c.item = ws.list(kind="amendment")[0].item_id
    yield c
    use_packs_root(None)


def v(ctx):
    return ctx.ws.get(ctx.item).content_version


def _to_checked(ctx):
    propose_outline(ctx, ctx.item, actor="tung")
    write_draft(ctx, ctx.item, actor="tung")
    return check_draft(ctx, ctx.item, actor="tung")


def test_brief_has_evidence(ctx):
    point = ctx.ws.get(ctx.item).payload["brief"]["points"][0]
    assert point["rule_key"] == RULE_KEY and point["law_values"]["min_wage"]["value"] == 5310000
    assert point["law_quote"]["pid"] == "nghi-dinh:293/2025/NĐ-CP#d3"


def test_full_flow_to_published(ctx):
    it = propose_outline(ctx, ctx.item, actor="tung")
    assert it.state == "outline" and it.payload["outline"]["items"][0]["rule_key"] == RULE_KEY
    it = write_draft(ctx, ctx.item, actor="tung")
    assert it.state == "draft" and it.payload["label"].startswith("Nội dung do AI soạn")
    assert not it.payload["draft"]["articles"][0].get("uncited")
    it = check_draft(ctx, ctx.item, actor="tung")
    assert it.state == "checked" and it.payload["check"]["passed"]
    it = approve_amendment(ctx.ws, ctx.item, actor="tung", note="đồng ý")
    assert it.state == "approved" and "đã duyệt bởi tung" in it.payload["label"]
    with pytest.raises(InvalidTransition):
        render_amendment(ctx.ws, ctx.item)                  # đã duyệt nhưng chưa xuất bản: chưa có file
    with pytest.raises(ValueError):
        publish_amendment(ctx.ws, ctx.item, actor="")       # xuất bản phải có người thực hiện
    it = publish_amendment(ctx.ws, ctx.item, actor="huy")
    assert it.state == "published" and ctx.ws.audit(ctx.item)[-1].actor == "huy"
    rows = len(ctx.ws.audit(ctx.item))
    name, data = render_amendment(ctx.ws, ctx.item)
    text = data.decode("utf-8")
    assert name.endswith(".md") and "đã duyệt bởi tung" in text and "5.400.000" in text and "Trích dẫn" in text
    assert len(ctx.ws.audit(ctx.item)) == rows                 # tải về chỉ đọc, không ghi audit


def test_check_passes_and_contract_store_untouched(ctx):
    before = ctx.contracts().ids()
    it = _to_checked(ctx)
    assert it.state == "checked" and ctx.contracts().ids() == before
    assert ctx.contracts().get("demo-low").facts["candidates"]["salary"][-1]["value"] == "5.000.000 đồng/tháng"


def test_check_fails_when_violation_remains(ctx):
    ctx.llm.new_salary = "5.100.000 đồng/tháng"
    it = _to_checked(ctx)
    assert it.state == "draft" and not it.payload["check"]["passed"]
    assert it.payload["check"]["still_failing"] == [RULE_KEY]
    with pytest.raises(InvalidTransition):
        approve_amendment(ctx.ws, ctx.item, actor="tung", note="ok")


def test_verdict_unknown_and_new_failures():
    ok = result(*WAGE, "PASS")
    unknown = result(*WAGE, "UNKNOWN")
    other_fail = result("hours.normal", "r1", "FAIL")
    assert verdict([], [ok], {RULE_KEY}, ["p0.d2"])["passed"]
    out = verdict([], [unknown], {RULE_KEY}, ["p0.d2"])
    assert not out["passed"] and out["unresolved"] == [RULE_KEY]
    out = verdict([ok], [ok, other_fail], {RULE_KEY}, ["p0.d2"])
    assert not out["passed"] and out["new_failures"] == ["hours.normal/r1"]
    assert not verdict([], [ok], {RULE_KEY}, [])["passed"]


def test_check_requires_recognised_amendment(ctx):
    """Phụ lục không chỉ ra điều nào của hợp đồng bị sửa -> chưa đạt."""
    propose_outline(ctx, ctx.item, actor="tung")
    it = write_draft(ctx, ctx.item, actor="tung")
    draft = dict(it.payload["draft"])
    draft["articles"] = [dict(draft["articles"][0], text="Mức lương chính là 5.400.000 đồng/tháng.")]
    edit_draft(ctx, ctx.item, actor="tung", draft=draft, expected_version=v(ctx))
    it = check_draft(ctx, ctx.item, actor="tung")
    assert it.state == "draft" and it.payload["check"]["amended_units"] == []


def test_outline_edit_invalidates_draft_and_check(ctx):
    _to_checked(ctx)
    outline = {"items": [{"clause_ref": "Điều 2", "change": "Nâng lương lên 5.500.000", "rule_key": RULE_KEY}]}
    it = edit_outline(ctx.ws, ctx.item, actor="tung", outline=outline, expected_version=v(ctx))
    assert it.state == "outline" and it.payload["draft"] is None and it.payload["check"] is None
    with pytest.raises(InvalidTransition):
        approve_amendment(ctx.ws, ctx.item, actor="tung", note="ok")


def test_brief_edit_clears_everything(ctx):
    _to_checked(ctx)
    brief = dict(ctx.ws.get(ctx.item).payload["brief"], note="Chỉ sửa lương, giữ nguyên điều khác")
    it = edit_brief(ctx.ws, ctx.item, actor="tung", brief=brief, expected_version=v(ctx))
    assert it.state == "brief" and it.payload["outline"] is None and it.payload["draft"] is None


def test_outline_rule_key_must_be_in_brief(ctx):
    with pytest.raises(ValueError):
        edit_outline(ctx.ws, ctx.item, actor="tung", outline={"items": [{"clause_ref": "Điều 9", "change": "x",
                                                                          "rule_key": "hours.normal/r1"}]},
                     expected_version=v(ctx))


def test_uncited_article_marked(ctx):
    ctx.llm.cite_law = "câu không có trong nghị định"
    propose_outline(ctx, ctx.item, actor="tung")
    it = write_draft(ctx, ctx.item, actor="tung")
    assert it.payload["draft"]["articles"][0]["uncited"] is True
    assert ctx.ws.metrics("appendix.uncited")


def test_unapproved_cannot_publish(ctx):
    _to_checked(ctx)
    with pytest.raises(InvalidTransition):
        publish_amendment(ctx.ws, ctx.item, actor="tung")


def test_edit_after_approve_requires_reapproval(ctx):
    _to_checked(ctx)
    approve_amendment(ctx.ws, ctx.item, actor="tung", note="ok")
    draft = dict(ctx.ws.get(ctx.item).payload["draft"])
    draft["title"] = "PHỤ LỤC SỐ 02"
    it = edit_draft(ctx, ctx.item, actor="huy", draft=draft, expected_version=v(ctx))
    assert it.state == "draft" and it.payload["check"] is None and "chưa duyệt" in it.payload["label"]


def test_reject_requires_reason(ctx):
    with pytest.raises(ValueError):
        reject_amendment(ctx.ws, ctx.item, actor="tung", reason="")
    assert reject_amendment(ctx.ws, ctx.item, actor="tung", reason="Hai bên sẽ ký lại hợp đồng mới").state == "rejected"


def test_uncited_article_fails_check(ctx):
    """S5: điều phụ lục thiếu trích dẫn hợp lệ -> kiểm tra không đạt -> không duyệt được."""
    ctx.llm.cite_law = "câu không có trong nghị định"
    it = _to_checked(ctx)
    assert it.state == "draft" and not it.payload["check"]["passed"] and it.payload["check"]["uncited"] == [1]
    with pytest.raises(InvalidTransition):
        approve_amendment(ctx.ws, ctx.item, actor="tung", note="ok")


def test_old_law_quote_for_amended_provision(tmp_path):
    """T5: sửa một điều khoản -> câu luật cũ là phiên bản điều khoản ngay trước ngày sửa."""
    from rag.watch.appendix import _old_law_quote
    from tests.w05_helpers import KEY
    mgr = make_manager(tmp_path / "legal")
    c = W05Context(None, mgr, None, tmp_path, GateConfig("t", "network", 3, 2), [], llm_factory=lambda: None,
                   contracts=lambda: None)
    q = _old_law_quote(c, {"pid": f"{KEY}#d2", "effective_from": "2027-01-01", "document_key": KEY}, {})
    assert q["pid"] == f"{KEY}#d2" and "mọi tổ chức" in q["text"]
    assert _old_law_quote(c, {"pid": f"{KEY}#d2", "effective_from": "2020-01-01", "document_key": KEY}, {}) is None


@pytest.mark.parametrize("step", ["outline", "draft", "check"])
def test_llm_step_does_not_overwrite_concurrent_edit(ctx, step):
    """Review I4: người dùng sửa mục trong lúc bước LLM đang chạy -> bước LLM báo xung đột phiên bản, không ghi đè."""
    from rag.watch.store import StaleItemError
    if step in ("draft", "check"):
        propose_outline(ctx, ctx.item, actor="tung")
    if step == "check":
        write_draft(ctx, ctx.item, actor="tung")
    real = ctx.llm.complete
    edited = {}

    def complete(system, user):
        if not edited:                         # người dùng sửa ghi chú brief đúng lúc LLM đang chạy
            brief = dict(ctx.ws.get(ctx.item).payload["brief"], note="người dùng vừa sửa")
            edited["item"] = edit_brief(ctx.ws, ctx.item, actor="huy", brief=brief, expected_version=v(ctx))
        return real(system, user)
    ctx.llm.complete = complete
    fn = {"outline": propose_outline, "draft": write_draft, "check": check_draft}[step]
    with pytest.raises(StaleItemError):
        fn(ctx, ctx.item, actor="tung")
    it = ctx.ws.get(ctx.item)
    assert it.state == "brief" and it.payload["brief"]["note"] == "người dùng vừa sửa"
    assert it.payload["outline"] is None and it.payload["check"] is None
