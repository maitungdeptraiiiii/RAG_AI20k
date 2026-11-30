"""W05 Task 10: soát lại hợp đồng bị ảnh hưởng (rules_only, không LLM) -> phân loại -> cảnh báo + brief phụ lục."""
from datetime import date

import pytest

from rag.contracts.store import ContractStore
from rag.rules.loader import use_packs_root
from rag.watch import W05Context
from rag.watch.gates import GateConfig
from rag.watch.impact import Change, Touch
from rag.watch.recheck import answer_missing, mark_stale, recheck_all, recheck_impact
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore
from tests.w05_helpers import make_contract, make_manager, result

WAGE = ("wage.minimum_regional", "r1")
TOUCH = Touch(*WAGE, "value_source",
              Change("nghi-dinh:74/2024/NĐ-CP", None, "THAY_THE", date(2026, 1, 1), "nghi-dinh:293/2025/NĐ-CP"),
              "min_wage")
PASS_2025 = [result(*WAGE, "PASS", law_values={"min_wage": {"value": 4960000, "unit": "vnd"}},
                    facts_used={"base_salary_vnd": {"value": 5000000, "unit": "vnd", "quote": "5.000.000 đồng/tháng"}})]


@pytest.fixture
def ctx(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    store = ContractStore(tmp_path / "contracts")
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws), w05, GateConfig("t", "network", 3, 2), [],
                   llm_factory=lambda: None, contracts=lambda: store)
    c.releases.current()
    yield c
    use_packs_root(None)


def _impact(ctx, cid, salary, *, region="I"):
    c = make_contract(cid, sign=date(2025, 6, 1), term="36 tháng", salary=salary, results=PASS_2025)
    if region:
        c.concept_check["user_facts"] = {"wage_region": region}
    ctx.contracts().add(c, original=b"x", suffix=".txt")
    rel = ctx.releases.current().release_id
    return ctx.ws.create("impact", "open", cid, {"touches": [TOUCH.to_json()], "check_day": "2026-01-01",
                                                 "term_unknown": False, "document_kind": "labor_contract"},
                         actor="system", release_id=rel, contract_id=cid).item_id


def test_pass_to_fail_creates_alert_and_brief(ctx):
    iid = _impact(ctx, "demo-low", "5.000.000 đồng/tháng")
    it = recheck_impact(ctx, iid)
    assert it.state == "action_needed"
    change = it.payload["diff"][0]
    assert change["rule_key"] == "wage.minimum_regional/r1" and (change["before"], change["after"]) == ("PASS", "FAIL")
    alerts = ctx.ws.alerts()
    assert [(a["contract_id"], a["rule_key"], a["level"]) for a in alerts] == [("demo-low", "wage.minimum_regional/r1",
                                                                              "action")]
    briefs = ctx.ws.list(kind="amendment")
    assert len(briefs) == 1 and briefs[0].state == "brief" and briefs[0].contract_id == "demo-low"
    point = briefs[0].payload["brief"]["points"][0]
    assert point["rule_key"] == "wage.minimum_regional/r1" and point["law_values"]["min_wage"]["value"] == 5310000
    assert briefs[0].payload["impact_id"] == iid and briefs[0].payload["outline"] is None


def test_unchanged_is_info_no_alert(ctx):
    it = recheck_impact(ctx, _impact(ctx, "demo-high", "6.000.000 đồng/tháng"))
    assert it.state == "info" and ctx.ws.alerts() == [] and ctx.ws.list(kind="amendment") == []


def test_missing_region_asks_question(ctx):
    it = recheck_impact(ctx, _impact(ctx, "demo-noregion", "5.000.000 đồng/tháng", region=None))
    assert it.state == "missing_facts"
    assert [q["fact"] for q in it.payload["questions"]] == ["wage_region"]
    assert ctx.ws.alerts()[0]["level"] == "missing_facts"


def test_answer_missing_reruns(ctx):
    iid = _impact(ctx, "demo-noregion", "5.000.000 đồng/tháng", region=None)
    recheck_impact(ctx, iid)
    it = answer_missing(ctx, iid, actor="tung", answers={"wage_region": "I"})
    assert it.state == "action_needed" and it.payload["user_facts"] == {"wage_region": "I"}


def test_second_recheck_no_duplicate_alert_or_brief(ctx):
    iid = _impact(ctx, "demo-low", "5.000.000 đồng/tháng")
    recheck_impact(ctx, iid)
    recheck_impact(ctx, iid)
    assert len(ctx.ws.alerts()) == 1 and len(ctx.ws.list(kind="amendment")) == 1


def test_recheck_all_and_mark_stale(ctx):
    a = _impact(ctx, "demo-low", "5.000.000 đồng/tháng")
    b = _impact(ctx, "demo-high", "6.000.000 đồng/tháng")
    rel = ctx.releases.current().release_id
    assert recheck_all(ctx, rel) == {"action_needed": 1, "info": 1}
    assert mark_stale(ctx.ws, "r-9999") == 2
    assert {ctx.ws.get(a).state, ctx.ws.get(b).state} == {"stale"}
