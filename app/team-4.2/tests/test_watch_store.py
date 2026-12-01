"""W05 Task 3: kho mục duyệt — trạng thái hợp lệ, audit cùng giao dịch, chống lặp, phiên bản nội dung, cảnh báo."""
from datetime import datetime, timedelta, timezone

import pytest

from rag.watch.store import InvalidTransition, StaleItemError, WorkflowStore

T0 = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    clock = iter(T0 + timedelta(minutes=i) for i in range(1000))
    return WorkflowStore(tmp_path / "workflow.sqlite", now=lambda: next(clock))


def test_transition_writes_audit_atomically(store):
    it = store.create("law_change", "detected", "NĐ X", {"keys": ["nghi-dinh:1/2026/NĐ-CP"]}, actor="system",
                      dedupe_key="k1")
    store.transition(it.item_id, "analyzing", actor="tung", action="approve", reason="ok")
    rows = store.audit(it.item_id)
    assert [(r.action, r.from_state, r.to_state, r.actor) for r in rows] == [
        ("create", None, "detected", "system"), ("approve", "detected", "analyzing", "tung")]
    assert store.get(it.item_id).state == "analyzing"


def test_reject_requires_reason(store):
    it = store.create("law_change", "detected", "NĐ X", {}, actor="system")
    with pytest.raises(ValueError, match="lý do"):
        store.transition(it.item_id, "rejected", actor="tung", action="reject", reason="  ")
    assert store.get(it.item_id).state == "detected"
    assert len(store.audit(it.item_id)) == 1


def test_actor_required(store):
    it = store.create("law_change", "detected", "NĐ X", {}, actor="system")
    with pytest.raises(ValueError):
        store.transition(it.item_id, "analyzing", actor="", action="approve")


def test_invalid_transition(store):
    it = store.create("law_change", "detected", "NĐ X", {}, actor="system")
    with pytest.raises(InvalidTransition):
        store.transition(it.item_id, "published", actor="tung", action="publish")


def test_dedupe_returns_none_even_after_reject(store):
    it = store.create("law_change", "detected", "NĐ X", {}, actor="system", dedupe_key="k1")
    store.transition(it.item_id, "rejected", actor="tung", action="reject", reason="không liên quan")
    assert store.create("law_change", "detected", "NĐ X", {}, actor="system", dedupe_key="k1") is None
    assert len(store.list(kind="law_change")) == 1


def test_edit_bumps_version_and_records_diff(store):
    it = store.create("pack_change", "proposed", "p", {"values": {"I": 1}, "note": "x"}, actor="system")
    it2 = store.transition(it.item_id, "proposed", actor="tung", action="edit",
                           payload={"values": {"I": 2}, "note": "x"})
    assert it2.content_version == 2 and it2.payload["values"] == {"I": 2}
    assert store.audit(it.item_id)[-1].diff == {"values": {"before": {"I": 1}, "after": {"I": 2}}}
    assert store.audit(it.item_id)[-1].content_version == 2


def test_transition_without_payload_keeps_version(store):
    it = store.create("law_change", "detected", "NĐ X", {"a": 1}, actor="system")
    it2 = store.transition(it.item_id, "analyzing", actor="tung", action="approve")
    assert it2.content_version == 1 and store.audit(it.item_id)[-1].diff is None


def test_stale_version_rejected(store):
    it = store.create("pack_change", "proposed", "p", {"v": 1}, actor="system")
    store.transition(it.item_id, "proposed", actor="tung", action="edit", payload={"v": 2}, expected_version=1)
    with pytest.raises(StaleItemError):
        store.transition(it.item_id, "proposed", actor="huy", action="edit", payload={"v": 3}, expected_version=1)


def test_list_filters(store):
    a = store.create("law_change", "detected", "a", {}, actor="system")
    store.create("impact", "open", "b", {}, actor="system", contract_id="c1", release_id="r-0002")
    store.transition(a.item_id, "analyzing", actor="tung", action="approve")
    assert [i.title for i in store.list(kind="impact")] == ["b"]
    assert [i.title for i in store.list(states={"analyzing"})] == ["a"]
    assert store.list(kind="impact")[0].contract_id == "c1"


def test_amendment_cannot_skip_check(store):
    it = store.create("amendment", "draft", "pl", {}, actor="system")
    with pytest.raises(InvalidTransition):
        store.transition(it.item_id, "approved", actor="tung", action="approve")


def test_any_impact_can_go_stale(store):
    it = store.create("impact", "action_needed", "b", {}, actor="system")
    assert store.transition(it.item_id, "stale", actor="system", action="supersede").state == "stale"


def test_alert_dedupe_and_close(store):
    assert store.add_alert("r-0002", "c1", "wage.min_wage/r1", "action", "Lương thấp hơn mức tối thiểu", "i1")
    assert not store.add_alert("r-0002", "c1", "wage.min_wage/r1", "action", "lặp", "i1")
    alerts = store.alerts()
    assert len(alerts) == 1 and alerts[0]["level"] == "action"
    store.close_alert(alerts[0]["alert_id"], "tung")
    assert store.alerts() == [] and len(store.alerts(open_only=False)) == 1


def test_runs_and_metrics(store):
    rid = store.start_run("replay")
    store.finish_run(rid, checked=3, new=1, errors=0)
    run = store.runs()[0]
    assert run["mode"] == "replay" and run["new"] == 1 and run["finished_at"] is not None
    store.record_metric("llm.latency_s", 1.5, {"step": "pack"})
    store.record_metric("llm.latency_s", 2.5, {"step": "outline"})
    assert [m["labels"]["step"] for m in store.metrics("llm.latency_s")] == ["pack", "outline"]


def test_no_new_alert_while_same_one_is_open(store):
    assert store.add_alert("r-0002", "c1", "wage.minimum_regional/r1", "action", "lần 1", "i1")
    assert not store.add_alert("r-0003", "c1", "wage.minimum_regional/r1", "action", "lần 2", "i1")
    store.close_alert(store.alerts()[0]["alert_id"], "tung")
    assert store.add_alert("r-0004", "c1", "wage.minimum_regional/r1", "action", "lần 3", "i1")


def test_alerts_filtered_by_contract(store):
    store.add_alert("r-0002", "c1", "a/r1", "action", "m1", "i1")
    store.add_alert("r-0002", "c2", "a/r1", "missing_facts", "m2", "i2")
    assert [a["contract_id"] for a in store.alerts(contract_id="c2")] == ["c2"]
    assert len(store.alerts()) == 2


def _race(store, monkeypatch, hook_name, fn_a, fn_b):
    """Chạy hai thao tác trên hai luồng, cả hai dừng ở `hook_name` (sau bước kiểm) chờ nhau tối đa 1 s."""
    import threading
    barrier = threading.Barrier(2)
    real = getattr(WorkflowStore, hook_name)

    def slow(*a, **k):
        out = real(*a, **k)
        if threading.current_thread().name.startswith("race"):
            try:
                barrier.wait(timeout=1)
            except threading.BrokenBarrierError:
                pass
        return out
    monkeypatch.setattr(WorkflowStore, hook_name, staticmethod(slow))          # _item, _next đều là staticmethod
    res = {}

    def go(name, fn):
        try:
            res[name] = fn()
        except Exception as exc:  # noqa: BLE001
            res[name] = exc
    ts = [threading.Thread(target=go, args=("a", fn_a), name="race-a"),
          threading.Thread(target=go, args=("b", fn_b), name="race-b")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    monkeypatch.undo()
    return res


def test_concurrent_transitions_only_one_wins(store, monkeypatch):
    """Review I2: duyệt và từ chối cùng lúc một mục -> chỉ một thao tác thành công, audit chỉ có một dòng chuyển."""
    it = store.create("law_change", "detected", "NĐ X", {}, actor="system")
    res = _race(store, monkeypatch, "_item",
                lambda: store.transition(it.item_id, "analyzing", actor="tung", action="approve"),
                lambda: store.transition(it.item_id, "rejected", actor="huy", action="reject", reason="r"))
    ok = [r for r in res.values() if not isinstance(r, Exception)]
    assert len(ok) == 1, res
    assert [a.action for a in store.audit(it.item_id)][1:] in (["approve"], ["reject"])


def test_concurrent_create_same_dedupe_key(store, monkeypatch):
    """Review I2: watcher nền và nút "Kiểm nguồn" cùng tạo một mục -> một mục, bên kia nhận None (không IntegrityError)."""
    res = _race(store, monkeypatch, "_next",
                lambda: store.create("law_change", "detected", "a", {}, actor="system", dedupe_key="k"),
                lambda: store.create("law_change", "detected", "b", {}, actor="system", dedupe_key="k"))
    assert sorted(type(r).__name__ for r in res.values()) == ["Item", "NoneType"], res
    assert len(store.list(kind="law_change")) == 1
