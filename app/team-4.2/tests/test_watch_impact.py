"""W05 Task 8: điều khoản bị đổi -> rule bị chạm -> hợp đồng ứng viên (còn hiệu lực)."""
from datetime import date

import pytest

from rag.contracts.store import ContractStore
from rag.rules.loader import load_packs, use_packs_root
from rag.watch import W05Context
from rag.watch.gates import GateConfig
from rag.watch.impact import (Change, active_on, changes_between, compute_impact, pid_related, plan_impact,
                              touched_rules)
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore
from tests.test_watch_detect import NEW_KEY, _replay
from tests.w05_helpers import KEY, make_contract, make_manager, result

BLLD = "bo-luat:45/2019/QH14"
WAGE = ("wage.minimum_regional", "r1")
REPLACED_74 = Change("nghi-dinh:74/2024/NĐ-CP", None, "THAY_THE", date(2026, 1, 1), "nghi-dinh:293/2025/NĐ-CP")


@pytest.fixture(scope="module")
def cat():
    return load_packs(["labor"])


def test_pid_related_levels():
    assert pid_related(f"{BLLD}#d90", f"{BLLD}#d90.k2") and pid_related(f"{BLLD}#d90.k2.a", f"{BLLD}#d90")
    assert pid_related(f"{BLLD}#d90.k2", f"{BLLD}#d90.k2")
    assert not pid_related(f"{BLLD}#d90.k1", f"{BLLD}#d90.k2") and not pid_related(f"{BLLD}#d9", f"{BLLD}#d90")
    assert not pid_related(f"{BLLD}#d90", "bo-luat:91/2015/QH13#d90")


def test_repeal_document_touches_value_source(cat):
    hit = [x for x in touched_rules([REPLACED_74], cat) if (x.concept_id, x.rule_id) == WAGE]
    assert hit and hit[0].via == "value_source" and hit[0].law_value == "min_wage"


def test_anchor_touch(cat):
    t = touched_rules([Change(BLLD, f"{BLLD}#d90", "REPLACE_ARTICLE", date(2027, 1, 1), "luat:1/2027/QH16")], cat)
    hit = [x for x in t if (x.concept_id, x.rule_id) == WAGE]
    assert hit and hit[0].via == "anchor" and hit[0].law_value is None
    assert not touched_rules([Change(BLLD, f"{BLLD}#d300", "REPLACE_ARTICLE", None, "x")], cat)


def test_active_on(cat):
    d = date(2026, 1, 1)
    assert active_on(make_contract("a", sign=date(2024, 1, 1), term="12 tháng"), d, cat) is False
    assert active_on(make_contract("b", sign=date(2025, 6, 1), term="36 tháng"), d, cat) is True
    assert active_on(make_contract("c", sign=date(2025, 10, 1), term="6 tháng"), d, cat) is True
    assert active_on(make_contract("d", sign=date(2025, 6, 1), indefinite=True), d, cat) is True
    assert active_on(make_contract("e", sign=date(2025, 6, 1)), d, cat) is None
    assert active_on(make_contract("f", sign=None, term="12 tháng"), d, cat) is None
    assert active_on(make_contract("g", sign=date(2026, 6, 1), term="12 tháng"), d, cat) is True   # ký sau ngày đổi


def test_changes_between_finds_new_operations(tmp_path):
    from rag.watch.detect import ReplaySource
    mgr = make_manager(tmp_path / "legal")
    old = mgr.current().snapshot_id
    found = ReplaySource(_replay(tmp_path)).find(mgr, set())[0][0]

    def add(svc):
        svc.store.upsert_document(found.document)
        for r in found.relations:
            svc.store.add_relation(r)
    new = mgr.write("add", "tung", add).snapshot.snapshot_id
    changes = changes_between(mgr.store(old), mgr.store(new))
    assert any(c.pid == f"{KEY}#d2" and c.source_key == found.document.document_key for c in changes)
    assert changes_between(mgr.store(new), mgr.store(new)) == []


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


def _add(ctx, contract):
    ctx.contracts().add(contract, original=b"x", suffix=".txt")


def test_compute_impact(ctx, monkeypatch):
    wage_ok = [result(*WAGE, "PASS")]
    _add(ctx, make_contract("demo-low", sign=date(2025, 6, 1), term="36 tháng", results=wage_ok))
    _add(ctx, make_contract("demo-expired", sign=date(2024, 1, 1), term="12 tháng", results=wage_ok))
    _add(ctx, make_contract("demo-noterm", sign=date(2025, 6, 1), results=wage_ok, release_id="r-0001"))
    _add(ctx, make_contract("demo-unchecked", sign=date(2025, 6, 1), term="36 tháng", checked=False))
    _add(ctx, make_contract("demo-other", sign=date(2025, 6, 1), term="36 tháng",
                            results=[result("hours.normal", "r1", "PASS")]))
    old = ctx.releases.current()
    new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id, gate_report=None,
                              reason="t", actor="tung")
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [REPLACED_74])
    out = compute_impact(ctx, old, new)
    items = {i.contract_id: i for i in ctx.ws.list(kind="impact")}
    assert set(items) == {"demo-low", "demo-noterm"}
    assert out["unchecked"] == ["demo-unchecked"] and out["expired"] == ["demo-expired"]
    low = items["demo-low"]
    assert low.state == "open" and low.release_id == new.release_id
    assert low.payload["check_day"] == "2026-01-01" and low.payload["term_unknown"] is False
    assert low.payload["touches"][0]["rule_key"] == "wage.minimum_regional/r1"
    assert items["demo-noterm"].payload["term_unknown"] is True
    assert compute_impact(ctx, old, new)["items"] == []          # chạy lại không tạo trùng


def test_unchecked_and_legacy_contracts(ctx, monkeypatch):
    """Không có release_id (soát trước W05) vẫn được tính; chưa soát thì chỉ ghi vào danh sách chưa soát."""
    _add(ctx, make_contract("legacy", sign=date(2025, 6, 1), term="36 tháng", results=[result(*WAGE, "PASS")]))
    _add(ctx, make_contract("never", sign=date(2025, 6, 1), term="36 tháng", checked=False))
    old = ctx.releases.current()
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [REPLACED_74])
    out = compute_impact(ctx, old, old)
    assert [i.contract_id for i in ctx.ws.list(kind="impact")] == ["legacy"] and out["unchecked"] == ["never"]


def test_second_release_merges_into_live_impact(ctx, monkeypatch):
    """Bản phát hành luật thứ hai chạm cùng hợp đồng: gộp vào mục ảnh hưởng đang mở, không tạo mục (và brief) trùng."""
    _add(ctx, make_contract("demo-low", sign=date(2025, 6, 1), term="36 tháng", results=[result(*WAGE, "PASS")]))
    r1 = ctx.releases.current()
    r2 = ctx.releases.create(legal_snapshot_id=r1.legal_snapshot_id, pack_set_id=r1.pack_set_id, gate_report=None,
                             reason="a", actor="tung")
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [REPLACED_74])
    compute_impact(ctx, r1, r2)
    r3 = ctx.releases.create(legal_snapshot_id=r1.legal_snapshot_id, pack_set_id=r1.pack_set_id, gate_report=None,
                             reason="b", actor="tung")
    other = Change("nghi-dinh:293/2025/NĐ-CP", "nghi-dinh:293/2025/NĐ-CP#d3.k2", "REPLACE_CLAUSE", date(2027, 7, 1),
                   "nghi-dinh:999/2026/NĐ-CP")
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [other])
    out = compute_impact(ctx, r2, r3)
    items = ctx.ws.list(kind="impact")
    assert len(items) == 1 and out["items"] == [] and out["merged"] == [items[0].item_id]
    assert items[0].release_id == r3.release_id
    assert {t["change"]["source_key"] for t in items[0].payload["touches"]} == {
        "nghi-dinh:293/2025/NĐ-CP", "nghi-dinh:999/2026/NĐ-CP"}


def test_unsaved_contract_is_not_an_impact_candidate(ctx, monkeypatch):
    """D10: hợp đồng chưa lưu (persist=False, mất khi khởi động lại server) không được xét ảnh hưởng."""
    saved = make_contract("saved", sign=date(2025, 6, 1), term="36 tháng", results=[result(*WAGE, "PASS")])
    unsaved = make_contract("unsaved", sign=date(2025, 6, 1), term="36 tháng", results=[result(*WAGE, "PASS")])
    unsaved.persist = False
    _add(ctx, saved)
    _add(ctx, unsaved)
    old = ctx.releases.current()
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [REPLACED_74])
    out = compute_impact(ctx, old, old)
    assert [i.contract_id for i in ctx.ws.list(kind="impact")] == ["saved"]
    assert "unsaved" not in out["unchecked"]


def test_changes_between_detects_rewritten_text_of_existing_document(tmp_path):
    """Review I7: văn bản đã có, text đổi (vbpl sửa / tải lại bản đúng) -> mỗi Điều đổi là một thay đổi."""
    from dataclasses import replace
    from rag.legal.rawfiles import write_text
    from tests.w05_helpers import LAW_TEXT
    mgr = make_manager(tmp_path / "legal")
    old = mgr.current().snapshot_id
    new_text = LAW_TEXT.replace("mọi tổ chức", "mọi cơ quan, tổ chức")

    def rewrite(svc):
        raw = svc.store.path.parents[2] / "raw-v2"
        path, checksum = write_text(raw, KEY, new_text)
        svc.store.upsert_document(replace(svc.store.document(KEY), raw_text_path=str(path), raw_checksum=checksum))
    new = mgr.write("text đổi", "tung", rewrite).snapshot.snapshot_id
    changes = changes_between(mgr.store(old), mgr.store(new))
    assert [(c.document_key, c.pid, c.kind, c.source_key) for c in changes] == [(KEY, f"{KEY}#d2", "TEXT_CHANGED", KEY)]


def test_changes_between_sees_pending_becoming_approved(tmp_path):
    """Cùng một thao tác (cùng id) `pending` ở kho cũ, `approved` ở kho mới -> vẫn là một thay đổi."""
    from rag.legal.models import Address
    from rag.watch.detect import ReplaySource
    from tests.w05_helpers import NOW
    mgr = make_manager(tmp_path / "legal")
    found = ReplaySource(_replay(tmp_path)).find(mgr, set())[0][0]
    ids: list[str] = []

    def add_pending(svc):
        svc.store.upsert_document(found.document)
        for r in found.relations:
            svc.store.add_relation(r)
        svc.plan_operations(NEW_KEY)
        [op] = [o for o in svc.store.operations(target_key=KEY) if o.target == Address("2")]
        svc.store.set_review(op.operation_id, "pending", "tung", "chờ xem", NOW)
        ids.append(op.operation_id)
    a = mgr.write("pending", "tung", add_pending).snapshot.snapshot_id
    b = mgr.write("approve", "tung", lambda svc: svc.store.set_review(
        ids[0], "approved", "tung", "ok", NOW)).snapshot.snapshot_id
    assert mgr.store(a).operation(ids[0]).review_status == "pending"
    assert mgr.store(b).operation(ids[0]).review_status == "approved"
    changes = changes_between(mgr.store(a), mgr.store(b))
    assert [c for c in changes if c.pid == f"{KEY}#d2"] == [
        Change(KEY, f"{KEY}#d2", "REPLACE_ARTICLE", date(2027, 1, 1), NEW_KEY)]


def test_plan_impact_writes_nothing(ctx, monkeypatch):
    wage_ok = [result(*WAGE, "PASS")]
    _add(ctx, make_contract("demo-low", sign=date(2025, 6, 1), term="36 tháng", results=wage_ok))
    _add(ctx, make_contract("demo-expired", sign=date(2024, 1, 1), term="12 tháng", results=wage_ok))
    _add(ctx, make_contract("demo-unchecked", sign=date(2025, 6, 1), term="36 tháng", checked=False))
    old = ctx.releases.current()
    new_store = ctx.snapshots.store(old.legal_snapshot_id)
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [REPLACED_74])
    before = ctx.ws.list()
    out = plan_impact(ctx, old, new_store, date(2026, 12, 2))
    assert ctx.ws.list() == before
    assert set(out) == {"touches", "contracts", "unchecked", "expired", "changes"}
    assert [c["contract_id"] for c in out["contracts"]] == ["demo-low"]
    assert out["contracts"][0]["filename"] == "demo-low.txt"
    assert "wage.minimum_regional/r1" in out["contracts"][0]["rule_keys"]
    assert any(t["rule_key"] == "wage.minimum_regional/r1" for t in out["touches"])
    assert out["unchecked"] == ["demo-unchecked"] and out["expired"] == ["demo-expired"] and out["changes"] == 1


def test_plan_impact_uses_new_day_when_change_has_no_date(ctx, monkeypatch):
    _add(ctx, make_contract("demo-low", sign=date(2025, 6, 1), term="36 tháng", results=[result(*WAGE, "PASS")]))
    old = ctx.releases.current()
    store = ctx.snapshots.store(old.legal_snapshot_id)
    undated = Change(REPLACED_74.document_key, None, "THAY_THE", None, REPLACED_74.source_key)
    monkeypatch.setattr("rag.watch.impact.changes_between", lambda a, b: [undated])
    assert plan_impact(ctx, old, store, date(2026, 1, 1))["expired"] == []
    assert plan_impact(ctx, old, store, date(2030, 1, 1))["expired"] == ["demo-low"]
