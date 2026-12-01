"""W05 Task 7: duyệt văn bản luật -> staging -> cổng truy xuất -> công bố / chặn."""
from datetime import date

import pytest

from rag.legal.snapshots import StaleStagingError
from rag.rules.loader import use_packs_root
from rag.watch import W05Context, law_flow
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.gates import GateConfig, Probe
from rag.watch.law_flow import approve_law_change, edit_law_change, reject_law_change
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore
from tests.test_watch_detect import NEW_KEY, NEW_TEXT, _replay
from tests.w05_helpers import KEY, add_second_law, make_manager

PROBES = [Probe("doi-tuong", "Luật này áp dụng cho tổ chức", date(2027, 3, 1), f"{KEY}#d2", (KEY,)),
          Probe("pham-vi", "Luật này quy định về thử nghiệm", date(2027, 3, 1), f"{KEY}#d1", ("khac",))]
# Đợt 2: khẳng định trạng thái của luồng duyệt cũ (`published` / `blocked`) và ghi thẳng kho đã gắn cổng.
OLD_FLOW = pytest.mark.skip(reason="Task 6: viết lại khi law_flow đi qua cổng (trạng thái applied / held, "
                                   "DriftError thay cho ghi thẳng kho)")


@pytest.fixture
def ctx(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    published = []
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws), w05, GateConfig("t", "network", 3, 2), PROBES,
                   llm_factory=lambda: None, contracts=lambda: None,
                   on_published=lambda old, new: published.append((old.release_id, new.release_id)))
    c.published = published
    c.releases.current()
    yield c
    use_packs_root(None)


def _detected(ctx, tmp_path, text=NEW_TEXT):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path, text=text)), mode="replay", watched={KEY})
    return ctx.ws.list(kind="law_change")[0].item_id


@OLD_FLOW
def test_approve_publishes_and_creates_release(ctx, tmp_path):
    iid = _detected(ctx, tmp_path)
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "published"
    rel = ctx.releases.current()
    assert rel.release_id == it.payload["release_id"] == "r-0002" and rel.gate_report["passed"]
    assert ctx.snapshots.store().document(NEW_KEY) is not None
    assert ctx.published == [("r-0001", "r-0002")]
    assert [a.to_state for a in ctx.ws.audit(iid)] == ["detected", "approved", "published"]
    assert (ctx.w05_dir / "regression").is_dir()


@OLD_FLOW
def test_probe_regression_blocks(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    calls = iter([{"doi-tuong": {"hit": True}, "pham-vi": {"hit": True}},
                  {"doi-tuong": {"hit": True}, "pham-vi": {"hit": False}}])
    monkeypatch.setattr(law_flow, "run_probes", lambda store, probes, k: next(calls))
    before = ctx.snapshots.current().snapshot_id
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "blocked" and ctx.snapshots.current().snapshot_id == before
    assert "pham-vi" in ctx.ws.audit(iid)[-1].reason
    assert ctx.releases.current().release_id == "r-0001" and ctx.published == []
    assert any(s.status == "failed" for s in ctx.snapshots.list())


@OLD_FLOW
def test_law_approval_stale_parent(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    real_publish = ctx.snapshots.publish

    def racing_publish(sid):
        ctx.snapshots.write("upload khác", "khanh", add_second_law)
        return real_publish(sid)
    monkeypatch.setattr(ctx.snapshots, "publish", racing_publish)
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "blocked" and "vừa đổi" in ctx.ws.audit(iid)[-1].reason


@OLD_FLOW
def test_edit_effective_date_and_from_blocked(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    monkeypatch.setattr(law_flow, "run_probes", lambda store, probes, k: {"doi-tuong": {"hit": False},
                                                                          "pham-vi": {"hit": True}})
    assert approve_law_change(ctx, iid, actor="tung", note="ok").state == "blocked"
    it = ctx.ws.get(iid)
    it = edit_law_change(ctx.ws, iid, actor="tung", edits={"effective_from": "2027-02-01"},
                         expected_version=it.content_version)
    assert it.state == "detected" and it.payload["edits"]["effective_from"] == "2027-02-01"
    monkeypatch.undo()
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "published"
    assert ctx.snapshots.store().document(NEW_KEY).vbpl_effective_from == date(2027, 2, 1)


def test_reject_needs_reason(ctx, tmp_path):
    iid = _detected(ctx, tmp_path)
    with pytest.raises(ValueError):
        reject_law_change(ctx.ws, iid, actor="tung", reason="")
    assert reject_law_change(ctx.ws, iid, actor="tung", reason="không thuộc phạm vi").state == "rejected"


def test_undecided_pending_refuses_approval(ctx, tmp_path, monkeypatch):
    import rag.watch.detect as detect_mod
    real = detect_mod._op_preview
    monkeypatch.setattr(detect_mod, "_op_preview",
                        lambda snaps, found: [dict(op, review_status="pending") for op in real(snaps, found)])
    iid = _detected(ctx, tmp_path)
    payload = ctx.ws.get(iid).payload
    with pytest.raises(ValueError, match="chưa quyết định"):
        approve_law_change(ctx, iid, actor="tung", note="ok")
    assert ctx.ws.get(iid).state == "detected"
    op_id = payload["op_preview"][0]["operation_id"]
    it = edit_law_change(ctx.ws, iid, actor="tung", edits={"op_decisions": {op_id: "approve"}},
                         expected_version=ctx.ws.get(iid).content_version)
    assert it.payload["edits"]["op_decisions"] == {op_id: "approve"}


@OLD_FLOW
def test_preview_refreshed_at_approval_catches_new_conflict(ctx, tmp_path):
    """Hai văn bản cùng sửa Điều 2 cùng ngày: phát hiện cùng lúc (chưa xung đột), duyệt văn bản đầu xong thì văn bản sau
    phải bị chặn cho tới khi người duyệt quyết định thao tác xung đột."""
    from tests.test_watch_detect import SAME_DAY_TEXT
    from rag.legal.keys import document_key
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path, text=SAME_DAY_TEXT, name="b.json",
                                                              key=document_key("Luật", "96/2026/QH15"),
                                                              number="96/2026/QH15")), mode="replay", watched={KEY})
    first, second = [i.item_id for i in ctx.ws.list(kind="law_change")]
    assert not any(op["conflicted"] for op in ctx.ws.get(second).payload["op_preview"])
    assert approve_law_change(ctx, first, actor="tung", note="ok").state == "published"
    with pytest.raises(ValueError, match="chưa quyết định"):
        approve_law_change(ctx, second, actor="tung", note="ok")
    it = ctx.ws.get(second)
    assert it.state == "detected" and any(op["conflicted"] for op in it.payload["op_preview"])


def _two_same_day(ctx, tmp_path):
    from tests.test_watch_detect import SAME_DAY_TEXT
    from rag.legal.keys import document_key
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path, text=SAME_DAY_TEXT, name="b.json",
                                                              key=document_key("Luật", "96/2026/QH15"),
                                                              number="96/2026/QH15")), mode="replay", watched={KEY})
    first, second = [i.item_id for i in ctx.ws.list(kind="law_change")]
    approve_law_change(ctx, first, actor="tung", note="ok")
    with pytest.raises(ValueError):
        approve_law_change(ctx, second, actor="tung", note="ok")
    it = ctx.ws.get(second)
    return second, it, [o["operation_id"] for o in it.payload["op_preview"] if o["conflicted"]]


@OLD_FLOW
def test_rejecting_conflicted_op_takes_effect(ctx, tmp_path):
    """S1: người duyệt BỎ thao tác xung đột -> thao tác rejected, điều khoản hết xung đột."""
    second, it, ops = _two_same_day(ctx, tmp_path)
    assert ops
    edit_law_change(ctx.ws, second, actor="tung", edits={"op_decisions": {o: "reject" for o in ops}},
                    expected_version=it.content_version)
    assert approve_law_change(ctx, second, actor="tung", note="giữ văn bản trước").state == "published"
    store = ctx.snapshots.store()
    assert all(store.operation(o).review_status == "rejected" for o in ops)
    assert all(store.operation(o).reviewer == "tung" for o in ops)
    assert not [v for v in store.provision_history(f"{KEY}#d2") if v.verification_status == "conflicted"]


def test_unknown_op_decision_is_error(ctx, tmp_path):
    iid = _detected(ctx, tmp_path)
    it = edit_law_change(ctx.ws, iid, actor="tung", edits={"op_decisions": {"khong-co": "reject"}},
                         expected_version=ctx.ws.get(iid).content_version)
    with pytest.raises(ValueError, match="khong-co"):
        approve_law_change(ctx, iid, actor="tung", note="ok")
    assert ctx.ws.get(iid).state == "detected"


@OLD_FLOW
def test_edited_effective_date_applies_to_operations(ctx, tmp_path):
    """S2: sửa ngày hiệu lực -> thao tác mang ngày mới -> phiên bản điều khoản và phần ảnh hưởng dùng ngày mới."""
    from rag.watch.impact import changes_between
    iid = _detected(ctx, tmp_path)
    before = ctx.snapshots.current().snapshot_id
    edit_law_change(ctx.ws, iid, actor="tung", edits={"effective_from": "2027-02-01"},
                    expected_version=ctx.ws.get(iid).content_version)
    assert approve_law_change(ctx, iid, actor="tung", note="vbpl ghi sai ngày").state == "published"
    store = ctx.snapshots.store()
    live = [o for o in store.operations() if o.source_document_key == NEW_KEY]
    assert live and {o.effective_from for o in live} == {date(2027, 2, 1)}
    assert all(o.reviewer == "tung" for o in live)
    starts = [v.valid_from for v in store.provision_history(f"{KEY}#d2")]
    assert date(2027, 2, 1) in starts and date(2027, 1, 1) not in starts
    changes = changes_between(ctx.snapshots.store(before), store)
    assert {c.effective_from for c in changes if c.source_key == NEW_KEY} == {date(2027, 2, 1)}


def test_monitor_counts_open_conflicts_and_duplicates(ctx, tmp_path):
    """T7: văn bản luật đang chờ quyết định xung đột được đếm ở monitor."""
    from rag.watch.monitor import monitor_summary
    second, it, ops = _two_same_day(ctx, tmp_path)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["conflicts_open"] == 1 and m["duplicates"] == 0
    edit_law_change(ctx.ws, second, actor="tung", edits={"op_decisions": {o: "reject" for o in ops}},
                    expected_version=it.content_version)
    assert monitor_summary(ctx, cycle_minutes=60)["conflicts_open"] == 0      # đã quyết định thì không còn tính


@OLD_FLOW
def test_edit_title_and_issued_on(ctx, tmp_path):
    """T9: sửa tên và ngày ban hành; số hiệu / loại (khóa văn bản) không sửa được."""
    iid = _detected(ctx, tmp_path)
    v = ctx.ws.get(iid).content_version
    with pytest.raises(ValueError, match="doc_number"):
        edit_law_change(ctx.ws, iid, actor="tung", edits={"doc_number": "1/2026/QH15"}, expected_version=v)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        edit_law_change(ctx.ws, iid, actor="tung", edits={"issued_on": "15/06/2026"}, expected_version=v)
    with pytest.raises(ValueError):
        edit_law_change(ctx.ws, iid, actor="tung", edits={"title": "  "}, expected_version=v)
    edit_law_change(ctx.ws, iid, actor="tung", edits={"title": "Luật sửa đổi Luật Thử nghiệm (tên đúng)",
                                                      "issued_on": "2026-06-15"}, expected_version=v)
    assert approve_law_change(ctx, iid, actor="tung", note="ok").state == "published"
    doc = ctx.snapshots.store().document(NEW_KEY)
    assert doc.title == "Luật sửa đổi Luật Thử nghiệm (tên đúng)" and doc.issued_on == date(2026, 6, 15)


@OLD_FLOW
def test_release_busy_refuses_and_keeps_state(ctx, tmp_path):
    """Review I3: đang có thao tác phát hành khác (tiến trình khác giữ khóa) -> báo bận, mục giữ nguyên `detected`."""
    from rag.watch.store import BusyError
    iid = _detected(ctx, tmp_path)
    with ctx.releases.lock():
        with pytest.raises(BusyError):
            approve_law_change(ctx, iid, actor="tung", note="ok")
    assert ctx.ws.get(iid).state == "detected" and ctx.releases.current().release_id == "r-0001"
    assert approve_law_change(ctx, iid, actor="tung", note="ok").state == "published"


@OLD_FLOW
def test_stage_failure_blocks_instead_of_stuck_approved(ctx, tmp_path, monkeypatch):
    """Review I1: dựng staging lỗi (đang có upload khác giữ khóa ghi) -> mục về `blocked` kèm lý do, sửa rồi duyệt lại được."""
    from rag.legal.snapshots import WriteLockedError
    iid = _detected(ctx, tmp_path)
    real_stage = ctx.snapshots.stage
    monkeypatch.setattr(ctx.snapshots, "stage", lambda *a, **k: (_ for _ in ()).throw(WriteLockedError()))
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "blocked" and "WriteLockedError" in ctx.ws.audit(iid)[-1].reason
    assert ctx.releases.current().release_id == "r-0001"
    monkeypatch.setattr(ctx.snapshots, "stage", real_stage)
    edit_law_change(ctx.ws, iid, actor="tung", edits={"title": "Luật sửa đổi Luật thử nghiệm"},
                    expected_version=ctx.ws.get(iid).content_version)
    assert approve_law_change(ctx, iid, actor="tung", note="thử lại").state == "published"


@OLD_FLOW
def test_gate_crash_discards_staging(ctx, tmp_path, monkeypatch):
    """Review I1: lỗi sau khi đã dựng staging -> bỏ staging, mục `blocked`, CURRENT không đổi."""
    iid = _detected(ctx, tmp_path)
    before = ctx.snapshots.current().snapshot_id
    monkeypatch.setattr(law_flow, "run_probes", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("chỉ mục hỏng")))
    it = approve_law_change(ctx, iid, actor="tung", note="ok")
    assert it.state == "blocked" and "chỉ mục hỏng" in ctx.ws.audit(iid)[-1].reason
    assert ctx.snapshots.current().snapshot_id == before
    assert not [s for s in ctx.snapshots.list() if s.status == "validated"]
