"""W05 Đợt 2 Task 6: luồng văn bản luật đi qua cổng — phát hiện tự áp dụng; mục bị giữ thì Admin sửa / áp dụng / từ chối."""
from datetime import date

import pytest

from rag.contracts.store import ContractStore
from rag.legal.keys import document_key
from rag.legal.snapshots import WriteLockedError
from rag.rules.loader import use_packs_root
from rag.watch import W05Context
from rag.watch.changeset import default_builders
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.gates import GateConfig, Probe
from rag.watch.law_flow import apply_law_change, edit_law_change, reject_law_change
from rag.watch.releases import ReleaseManager
from rag.watch.store import BusyError, WorkflowStore
from tests.test_watch_detect import NEW_KEY, SAME_DAY_TEXT, _replay, _replay_both
from tests.w05_helpers import KEY, hash_prepare_index, make_manager

PROBES = [Probe("doi-tuong", "Luật này áp dụng cho tổ chức", date(2027, 3, 1), f"{KEY}#d2", (KEY,)),
          Probe("pham-vi", "Luật này quy định về thử nghiệm", date(2027, 3, 1), f"{KEY}#d1", ("khac",))]
OTHER_KEY = document_key("Luật", "96/2026/QH15")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)


@pytest.fixture
def manual(monkeypatch):
    """Chế độ duyệt tay: mọi thay đổi phát hiện được đều bị giữ cho Admin."""
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")


@pytest.fixture
def ctx(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    contracts = ContractStore(tmp_path / "contracts")
    published = []
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws), w05, GateConfig("t", "network", 3, 2), PROBES,
                   llm_factory=lambda: None, contracts=lambda: contracts,
                   on_published=lambda old, new: published.append((old.release_id, new.release_id)))
    c.published = published
    c.prepare_index = hash_prepare_index(mgr)
    c.builders.update(default_builders(c))
    c.releases.current()
    yield c
    use_packs_root(None)


def _scan(ctx, source) -> dict:
    return run_detection(ctx.ws, ctx.snapshots, ReplaySource(source), mode="replay", watched={KEY}, ctx=ctx)


def _detected(ctx, tmp_path) -> str:
    """Quét có cổng; trả mã mục (trạng thái tùy cổng)."""
    _scan(ctx, _replay(tmp_path))
    return ctx.ws.list(kind="law_change")[-1].item_id


def _state(ctx):
    return (ctx.snapshots.current().snapshot_id, (ctx.w05_dir / "RELEASE").read_text(encoding="utf-8"),
            [r.release_id for r in ctx.releases.list()])


def _apply(ctx, item_id, note="đã đối chiếu", digest=None):
    digest = ctx.ws.get(item_id).payload["digest"] if digest is None else digest
    return apply_law_change(ctx, item_id, actor="tung", note=note, digest=digest,
                            content_version=ctx.ws.get(item_id).content_version)


def _edit(ctx, item_id, edits):
    return edit_law_change(ctx.ws, item_id, actor="tung", edits=edits,
                           expected_version=ctx.ws.get(item_id).content_version)


# --- phát hiện -----------------------------------------------------------------------------

def test_detect_applies_clean_law_change_automatically(ctx, tmp_path):
    out = _scan(ctx, _replay(tmp_path))
    (iid,) = out["new_items"]
    assert out["applied"] == [iid] and out["held"] == [] and out["errors"] == 0
    it = ctx.ws.get(iid)
    assert it.state == "applied" and it.release_id == ctx.releases.current().release_id == "r-0002"
    assert ctx.releases.current().actor == "system" and ctx.releases.current().gate_report["passed"]
    assert ctx.snapshots.store().document(NEW_KEY) is not None
    assert ctx.published == [("r-0001", "r-0002")]
    assert [a.to_state for a in ctx.ws.audit(iid)] == ["detected", "analyzing", "analyzing", "applied"]
    assert (ctx.w05_dir / "regression").is_dir()


def test_detect_holds_conflicting_law_change(ctx, tmp_path):
    """Hai văn bản cùng sửa Điều 2 cùng ngày trong MỘT lần quét: văn bản đầu được áp dụng, văn bản sau bị giữ và bảng
    thao tác của nó phải đánh dấu xung đột để Admin quyết định được."""
    out = _scan(ctx, _replay_both(tmp_path))
    first, second = out["new_items"]
    assert out["applied"] == [first] and out["held"] == [second]
    it = ctx.ws.get(second)
    assert it.state == "held" and any(op["conflicted"] for op in it.payload["op_preview"])
    assert [g["gate"] for g in it.payload["gates"] if not g["ok"]] == ["ops"]
    assert it.payload["digest"] and it.payload["diff"] and "impact" in it.payload
    assert ctx.releases.current().release_id == "r-0002" and ctx.snapshots.store().document(OTHER_KEY) is None


def test_manual_mode_holds_detected_change_and_admin_can_apply(ctx, tmp_path, manual):
    before = _state(ctx)
    out = _scan(ctx, _replay(tmp_path))
    (iid,) = out["new_items"]
    assert out["held"] == [iid] and out["applied"] == []
    assert "duyệt tay" in ctx.ws.audit(iid)[-1].reason and _state(ctx) == before
    it = _apply(ctx, iid)
    assert it.state == "applied" and it.payload["override"] == ["mode"]
    assert ctx.releases.current().actor == "tung" and ctx.published == [("r-0001", "r-0002")]
    last = ctx.ws.audit(iid)[-1]
    assert (last.action, last.actor, last.reason) == ("admin_apply", "tung", "đã đối chiếu")


# --- sửa -----------------------------------------------------------------------------------

def test_edit_then_apply_held_uses_edits(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    op_id = ctx.ws.get(iid).payload["op_preview"][0]["operation_id"]
    it = _edit(ctx, iid, {"op_decisions": {op_id: "approve"}})
    assert it.state == "held" and it.payload["edits"]["op_decisions"] == {op_id: "approve"}
    assert _apply(ctx, iid, note="nhận thao tác").state == "applied"
    op = ctx.snapshots.store().operation(op_id)
    assert (op.review_status, op.reviewer, op.review_note) == ("approved", "tung", "nhận thao tác")


def _two_held_after_first_applied(ctx, tmp_path):
    first, second = _scan(ctx, _replay_both(tmp_path))["new_items"]
    ops = [o["operation_id"] for o in ctx.ws.get(second).payload["op_preview"] if o["conflicted"]]
    assert ops
    return second, ops


def test_rejecting_conflicted_op_takes_effect(ctx, tmp_path):
    """S1: Admin BỎ thao tác xung đột -> thao tác rejected, điều khoản hết xung đột."""
    second, ops = _two_held_after_first_applied(ctx, tmp_path)
    _edit(ctx, second, {"op_decisions": {o: "reject" for o in ops}})
    # text điều khoản không đổi (thao tác trùng chỉ gây xung đột) nên bản đã xem vẫn đúng: áp dụng ngay
    it = _apply(ctx, second, note="giữ văn bản trước")
    assert it.state == "applied" and it.payload["override"] == []
    store = ctx.snapshots.store()
    assert all(store.operation(o).review_status == "rejected" for o in ops)
    assert all(store.operation(o).reviewer == "tung" for o in ops)
    assert not [v for v in store.provision_history(f"{KEY}#d2") if v.verification_status == "conflicted"]


def test_preview_refreshed_when_apply_finds_new_conflict(ctx, tmp_path, manual):
    """Hai mục cùng bị giữ khi chưa xung đột; áp dụng mục đầu xong thì mục sau vẫn `held` với bảng thao tác tính lại."""
    first, second = _scan(ctx, _replay_both(tmp_path))["new_items"]
    assert not any(op["conflicted"] for op in ctx.ws.get(second).payload["op_preview"])
    assert _apply(ctx, first).state == "applied"
    it = _apply(ctx, second)
    assert it.state == "held" and it.payload["digest_changed"]
    assert any(op["conflicted"] for op in it.payload["op_preview"])
    assert it == ctx.ws.get(second)


def test_edit_effective_date(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    it = _edit(ctx, iid, {"effective_from": "2027-02-01"})
    assert it.state == "held" and it.payload["edits"]["effective_from"] == "2027-02-01"
    assert _apply(ctx, iid).state == "held"             # ngày đổi nên nội dung khác bản đã xem
    assert _apply(ctx, iid).state == "applied"
    assert ctx.snapshots.store().document(NEW_KEY).vbpl_effective_from == date(2027, 2, 1)


def test_edited_effective_date_applies_to_operations(ctx, tmp_path, manual):
    """S2: sửa ngày hiệu lực -> thao tác mang ngày mới -> phiên bản điều khoản và phần ảnh hưởng dùng ngày mới."""
    from rag.watch.impact import changes_between
    iid = _detected(ctx, tmp_path)
    before = ctx.snapshots.current().snapshot_id
    _edit(ctx, iid, {"effective_from": "2027-02-01"})
    _apply(ctx, iid, note="vbpl ghi sai ngày")
    assert _apply(ctx, iid, note="vbpl ghi sai ngày").state == "applied"
    store = ctx.snapshots.store()
    live = [o for o in store.operations() if o.source_document_key == NEW_KEY]
    assert live and {o.effective_from for o in live} == {date(2027, 2, 1)}
    assert all(o.reviewer == "tung" for o in live)
    starts = [v.valid_from for v in store.provision_history(f"{KEY}#d2")]
    assert date(2027, 2, 1) in starts and date(2027, 1, 1) not in starts
    changes = changes_between(ctx.snapshots.store(before), store)
    assert {c.effective_from for c in changes if c.source_key == NEW_KEY and c.document_key == KEY} \
        == {date(2027, 2, 1)}


def test_edit_title_and_issued_on(ctx, tmp_path, manual):
    """T9: sửa tên và ngày ban hành; số hiệu / loại (khóa văn bản) không sửa được."""
    iid = _detected(ctx, tmp_path)
    for edits, match in (({"doc_number": "1/2026/QH15"}, "doc_number"), ({"issued_on": "15/06/2026"}, "YYYY-MM-DD"),
                         ({"title": "  "}, "Tên văn bản")):
        with pytest.raises(ValueError, match=match):
            _edit(ctx, iid, edits)
    _edit(ctx, iid, {"title": "Luật sửa đổi Luật Thử nghiệm (tên đúng)", "issued_on": "2026-06-15"})
    assert _apply(ctx, iid).state == "applied"
    doc = ctx.snapshots.store().document(NEW_KEY)
    assert doc.title == "Luật sửa đổi Luật Thử nghiệm (tên đúng)" and doc.issued_on == date(2026, 6, 15)


def test_edit_keeps_detected_and_refuses_other_states(ctx, tmp_path):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    iid = ctx.ws.list(kind="law_change")[0].item_id
    assert _edit(ctx, iid, {"title": "Tên mới"}).state == "detected"
    reject_law_change(ctx, iid, actor="tung", reason="không thuộc phạm vi")
    for state_setup in ("rejected", "blocked"):
        if state_setup == "blocked":                    # hàng của luồng duyệt cũ
            iid = ctx.ws.create("law_change", "blocked", "Mục cũ", {}, actor="system").item_id
        version = ctx.ws.get(iid).content_version
        with pytest.raises(ValueError, match="không sửa được"):
            _edit(ctx, iid, {"title": "Tên khác"})
        assert ctx.ws.get(iid).state == state_setup and ctx.ws.get(iid).content_version == version
    assert reject_law_change(ctx, iid, actor="tung", reason="khép mục cũ").state == "rejected"


# --- áp dụng / từ chối ---------------------------------------------------------------------

def test_apply_law_change_requires_digest(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    before, item = _state(ctx), ctx.ws.get(iid)
    for digest in ("", "   ", None):
        with pytest.raises(ValueError, match="Cần digest của bản đã xem"):
            apply_law_change(ctx, iid, actor="tung", note="ok", digest=digest,
                               content_version=item.content_version)
    assert ctx.ws.get(iid) == item and _state(ctx) == before


def test_apply_law_change_requires_note(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    with pytest.raises(ValueError, match="Ghi chú"):
        _apply(ctx, iid, note=" ")
    assert ctx.ws.get(iid).state == "held"


def test_apply_with_unseen_digest_stays_held(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    before = _state(ctx)
    it = _apply(ctx, iid, digest="khac")
    assert it.state == "held" and it.payload["digest_changed"] and _state(ctx) == before


def test_reject_held_changes_nothing(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    before = _state(ctx)
    with pytest.raises(ValueError):
        reject_law_change(ctx, iid, actor="tung", reason="")
    assert reject_law_change(ctx, iid, actor="tung", reason="không thuộc phạm vi").state == "rejected"
    assert _state(ctx) == before and ctx.published == []
    assert not [s for s in ctx.snapshots.list() if s.status in ("validated", "building")]


def test_reject_applied_item_is_refused(ctx, tmp_path):
    iid = _detected(ctx, tmp_path)
    with pytest.raises(ValueError):
        reject_law_change(ctx, iid, actor="tung", reason="muộn rồi")
    assert ctx.ws.get(iid).state == "applied"


def test_unknown_op_decision_is_error(ctx, tmp_path, manual):
    iid = _detected(ctx, tmp_path)
    _edit(ctx, iid, {"op_decisions": {"khong-co": "reject"}})
    before = _state(ctx)
    with pytest.raises(ValueError, match="khong-co"):
        _apply(ctx, iid)
    assert ctx.ws.get(iid).state == "held" and _state(ctx) == before


def test_release_busy_refuses_and_keeps_state(ctx, tmp_path, manual):
    """Review I3: đang có thao tác phát hành khác (tiến trình khác giữ khóa) -> báo bận, mục giữ nguyên."""
    iid = _detected(ctx, tmp_path)
    item = ctx.ws.get(iid)
    with ctx.releases.lock():
        with pytest.raises(BusyError):
            _apply(ctx, iid)
    assert ctx.ws.get(iid) == item and ctx.releases.current().release_id == "r-0001"
    assert _apply(ctx, iid).state == "applied"


def test_stage_failure_holds_and_can_be_retried(ctx, tmp_path, manual, monkeypatch):
    """Review I1: dựng staging lỗi -> báo lỗi, mục `held` kèm lý do; phân tích lại rồi áp dụng được."""
    iid = _detected(ctx, tmp_path)
    real_stage = ctx.snapshots.stage
    monkeypatch.setattr(ctx.snapshots, "stage", lambda *a, **k: (_ for _ in ()).throw(WriteLockedError()))
    with pytest.raises(WriteLockedError):
        _apply(ctx, iid)
    it = ctx.ws.get(iid)
    assert it.state == "held" and "digest" not in it.payload and ctx.releases.current().release_id == "r-0001"
    monkeypatch.setattr(ctx.snapshots, "stage", real_stage)
    assert _apply(ctx, iid, digest="chua-phan-tich").state == "held"
    assert _apply(ctx, iid).state == "applied"


def test_monitor_counts_open_conflicts_and_duplicates(ctx, tmp_path):
    """T7: văn bản luật đang chờ quyết định xung đột được đếm ở monitor."""
    from rag.watch.monitor import monitor_summary
    second, ops = _two_held_after_first_applied(ctx, tmp_path)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["conflicts_open"] == 1 and m["duplicates"] == 0 and m["queue"]["law_change"]["count"] == 1
    _edit(ctx, second, {"op_decisions": {o: "reject" for o in ops}})
    assert monitor_summary(ctx, cycle_minutes=60)["conflicts_open"] == 0      # đã quyết định thì không còn tính


def test_same_day_documents_in_separate_scans(ctx, tmp_path):
    _scan(ctx, _replay(tmp_path))
    out = _scan(ctx, _replay(tmp_path, text=SAME_DAY_TEXT, name="b.json", key=OTHER_KEY, number="96/2026/QH15"))
    assert out["held"] == out["new_items"] and out["applied"] == []
    assert any(op["conflicted"] for op in ctx.ws.get(out["held"][0]).payload["op_preview"])
