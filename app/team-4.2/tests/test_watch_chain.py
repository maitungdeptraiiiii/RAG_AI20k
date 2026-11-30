"""W05 Task 12: cả chuỗi phát lại NĐ 293/2025 — phát hiện -> duyệt luật -> ảnh hưởng -> đề xuất gói -> duyệt gói ->
soát lại -> phụ lục; rollback; monitor; CLI."""
from datetime import date

import pytest

from rag.rules.loader import use_packs_root
from rag.watch import after_release
from rag.watch.appendix import (approve_amendment, check_draft, propose_outline, publish_amendment,
                                render_amendment, write_draft)
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.law_flow import approve_law_change
from rag.watch.monitor import monitor_summary, rollback_and_verify
from rag.watch.pack_change import approve_pack_change
from tests.w05_chain import GOLD, K74, K293, RULE_KEY, build_chain


@pytest.fixture
def ctx(tmp_path):
    c = build_chain(tmp_path)
    yield c
    use_packs_root(None)


def _run_to_pack_approved(ctx):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    law = ctx.ws.list(kind="law_change")[0]
    assert law.payload["watched_targets"] == [K74]
    approve_law_change(ctx, law.item_id, actor="tung", note="NĐ lương vùng mới")
    packs = ctx.ws.list(kind="pack_change")
    assert len(packs) == 1 and packs[0].payload["proposal"]["values"] == GOLD and not packs[0].payload["errors"]
    approve_pack_change(ctx, packs[0].item_id, actor="tung", note="khớp bảng Vùng")


def test_full_chain_replay(ctx):
    _run_to_pack_approved(ctx)
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001", "r-0002", "r-0003"]
    states = {i.contract_id: i.state for i in ctx.ws.list(kind="impact") if i.state != "stale"}
    assert states == {"demo-low": "action_needed", "demo-high": "info", "demo-noregion": "missing_facts"}
    assert {a["contract_id"] for a in ctx.ws.alerts()} == {"demo-low", "demo-noregion"}
    amend = ctx.ws.list(kind="amendment")
    assert [a.contract_id for a in amend] == ["demo-low"]
    iid = amend[0].item_id
    propose_outline(ctx, iid, actor="tung")
    write_draft(ctx, iid, actor="tung")
    assert check_draft(ctx, iid, actor="tung").state == "checked"
    approve_amendment(ctx.ws, iid, actor="tung", note="ok")
    publish_amendment(ctx.ws, iid, actor="tung")
    name, data = render_amendment(ctx.ws, iid)
    assert "5.400.000" in data.decode("utf-8")


def test_impact_items_move_to_pack_release(ctx):
    _run_to_pack_approved(ctx)
    live = [i for i in ctx.ws.list(kind="impact") if i.state != "stale"]
    assert {i.release_id for i in live} == {"r-0003"}


def test_rollback_restores_probes_and_packs(ctx):
    _run_to_pack_approved(ctx)
    out = rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập rollback")
    assert out["probes"]["passed"], out["probes"]
    rel = ctx.releases.current()
    assert rel.pack_set_id == "set-0000" and rel.rolled_back_to == "r-0001"
    assert ctx.snapshots.store().document(K293) is None
    states = {i.state for i in ctx.ws.list(kind="impact")}
    assert states == {"stale"}


def test_monitor_counts(ctx):
    _run_to_pack_approved(ctx)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["last_run"]["mode"] == "replay" and m["source_errors"] == 0
    assert m["queue"]["amendment"]["count"] == 1 and m["alerts_open"] == 2
    assert m["impacted_contracts"] == 3 and m["llm"]["calls"] >= 1
    assert m["last_gate"]["passed"] is True and m["release"]["release_id"] == "r-0003"


def test_after_release_carries_open_impacts(ctx):
    _run_to_pack_approved(ctx)
    old = ctx.releases.current()
    new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id, gate_report=None,
                              reason="t", actor="tung")
    after_release(ctx, old, new)          # cùng luật, cùng gói: mục chuyển sang bản mới, không mất
    assert {i.release_id for i in ctx.ws.list(kind="impact") if i.state != "stale"} == {new.release_id}


def test_rollback_closes_open_amendments(ctx):
    _run_to_pack_approved(ctx)
    assert [a.state for a in ctx.ws.list(kind="amendment")] == ["brief"]
    rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập")
    amend = ctx.ws.list(kind="amendment")[0]
    assert amend.state == "rejected" and "rollback" in ctx.ws.audit(amend.item_id)[-1].reason
