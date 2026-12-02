"""W05 Đợt 2 Task 5: cổng duy nhất `apply_change` / `apply_held` / `reject_held`."""
from datetime import date

import json

import pytest

from rag.contracts.store import ContractStore
from rag.legal.keys import document_key
from rag.legal.rawfiles import write_text
from rag.legal.snapshots import SnapshotManager, StaleStagingError
from rag.rules.loader import use_packs_root
from rag.watch import GatewayResult, W05Context, apply_change, apply_held, gateway, reject_held
from rag.watch.changeset import ChangeSet, default_builders
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.diffs import digest_of
from rag.watch.gates import GateConfig, Probe
from rag.watch.releases import DriftError, ReleaseManager
from rag.watch.law_flow import edit_law_change
from rag.watch.store import BusyError, StaleItemError, WorkflowStore
from tests.test_legal_supplement import report
from tests.test_watch_detect import NEW_KEY, NEW_TEXT, _replay
from tests.w05_helpers import KEY, KEY2, LAW_TEXT, add_second_law, doc_keys, law_doc, hash_prepare_index, make_manager

PROBES = [Probe("doi-tuong", "Luật này áp dụng cho tổ chức", date(2027, 3, 1), f"{KEY}#d2", (KEY,)),
          Probe("pham-vi", "Luật này quy định về thử nghiệm", date(2027, 3, 1), f"{KEY}#d1", ("khac",))]
# Luật mới sửa một khoản không có trong luật đích: thao tác chờ duyệt (`operation.target_missing`)
PENDING_TEXT = NEW_TEXT.replace("1. Sửa đổi Điều 2 như sau:", "1. Sửa đổi khoản 5 Điều 2 như sau:").replace(
    "“Điều 2. Đối tượng\nLuật này áp dụng cho cơ quan, tổ chức và cá nhân.”", "“5. Nội dung mới.”")
EMPTY_KEY = document_key("Luật", "95/2026/QH15")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)


@pytest.fixture
def ctx(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    contracts = ContractStore(tmp_path / "contracts")
    published = []
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws), w05, GateConfig("t", "network", 3, 2), PROBES,
                   llm_factory=lambda: None, contracts=lambda: contracts)
    c.prepare_index = hash_prepare_index(mgr)
    c.on_published = lambda old, new: published.append((old.release_id, new.release_id))
    c.published = published
    c.builders.update(default_builders(c))
    c.releases.current()
    yield c
    use_packs_root(None)


# --- tiện ích ------------------------------------------------------------------------------

def _custom(ctx, name, fn) -> ChangeSet:
    ctx.builders[name] = lambda args: fn
    return ChangeSet(name, {})


def _supplement(ctx, tmp_path) -> ChangeSet:
    return ChangeSet("supplement", {"report_path": str(report(tmp_path / "legal"))})


def _detected(ctx, tmp_path, text=NEW_TEXT, name="replay.json") -> str:
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path, text=text, name=name)), mode="replay",
                  watched={KEY})
    return ctx.ws.list(kind="law_change")[-1].item_id


def _law(item_id) -> ChangeSet:
    return ChangeSet("law_item", {"item_id": item_id})


def _apply_detected(ctx, item_id, actor="system"):
    return apply_change(ctx, _law(item_id), source="vbpl", actor=actor, item_id=item_id)


def _rewrite_key(old: str, new: str):
    """Hàm ghi kho: sửa text của chính luật gốc."""
    def fn(svc):
        raw = svc.store.path.parents[2] / "raw"
        path, checksum = write_text(raw, KEY, LAW_TEXT.replace(old, new))
        svc.store.upsert_document(law_doc(KEY, "99/2024/QH15", "Luật thử nghiệm", date(2024, 1, 1), path, checksum))
    return fn


def _add_empty(svc):
    raw = svc.store.path.parents[2] / "raw"
    path, checksum = write_text(raw, EMPTY_KEY, "   \n")
    svc.store.upsert_document(law_doc(EMPTY_KEY, "95/2026/QH15", "Luật rỗng", date(2026, 1, 1), path, checksum))


def _outside(ctx) -> SnapshotManager:
    """Tiến trình khác chưa gắn cổng, cùng thư mục kho."""
    return SnapshotManager(ctx.snapshots.legal_dir)


def _state(ctx):
    return (ctx.snapshots.current().snapshot_id, (ctx.w05_dir / "RELEASE").read_text(encoding="utf-8"),
            [r.release_id for r in ctx.releases.list()])


def _orphans(ctx):
    return [s.snapshot_id for s in ctx.snapshots.list() if s.status in ("validated", "building")]


def _assert_untouched(ctx, before):
    assert _state(ctx) == before
    assert _orphans(ctx) == []
    assert ctx.published == []


def _actions(ctx, item_id):
    return [a.action for a in ctx.ws.audit(item_id)]


def _held(ctx, tmp_path, monkeypatch, cs=None):
    """Mục bị giữ vì chế độ duyệt tay; sau đó bật lại tự động."""
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    if cs is None:
        res = _apply_detected(ctx, _detected(ctx, tmp_path))
    else:
        res = apply_change(ctx, cs, source="upload", actor="khanh")
    monkeypatch.delenv("LAW_AUTO_APPLY")
    assert res.status == "held"
    return res.item


# --- đường đạt -----------------------------------------------------------------------------

def test_clean_change_applies_and_creates_release(ctx, tmp_path):
    first = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert isinstance(first, GatewayResult) and first.status == "applied" and first.error is None
    before = ctx.releases.current()
    res = apply_change(ctx, _supplement(ctx, tmp_path), source="cli:supplement", actor="tung")
    assert res.status == "applied", (res.error, [f.reason for f in res.findings])
    assert ctx.releases.current().release_id == res.release.release_id != before.release_id
    assert ctx.snapshots.current().snapshot_id == res.snapshot_id == res.release.legal_snapshot_id
    assert KEY2 in doc_keys(ctx.snapshots)
    it = res.item
    assert it.state == "applied" and it.release_id == res.release.release_id
    assert it.payload["release_id"] == res.release.release_id and len(it.payload["digest"]) == 64
    assert it.payload["source"] == "cli:supplement" and it.payload["change_set"]["type"] == "supplement"
    assert it.payload["base_snapshot_id"] == before.legal_snapshot_id
    assert {d["document_key"] for d in it.payload["diff"]} == {KEY2}
    assert it.payload["impact"]["contracts"] == []
    assert [f.gate for f in res.findings] == ["mode", "ops", "source", "size", "probes"]
    assert all(f.ok for f in res.findings) and [g["gate"] for g in it.payload["gates"]] == [f.gate for f in res.findings]
    assert it.payload.get("override") is None
    assert _actions(ctx, it.item_id) == ["create", "analyze", "publish"]
    assert res.release.reason == f"law:{it.item_id}" and res.release.actor == "tung"
    assert res.release.pack_set_id == before.pack_set_id and res.release.gate_report["passed"]
    snap = ctx.snapshots.current()
    assert (snap.gateway_item, snap.gateway_digest) == (it.item_id, it.payload["digest"])
    assert ctx.published[-1] == (before.release_id, res.release.release_id)
    assert _orphans(ctx) == []


def test_digest_covers_diff_and_impact_summary(ctx, tmp_path, monkeypatch):
    def impact(order):
        contracts = [{"contract_id": c, "filename": f"{c}.txt", "rule_keys": ["b/r1", "a/r1"][::order]}
                     for c in ("c2", "c1")[::order]]
        return lambda *a: {"touches": [{"rule_key": k, "via": "anchor"} for k in ("b/r1", "a/r1", "b/r1")[::order]],
                           "contracts": contracts, "unchecked": [], "expired": [], "changes": 1}
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    monkeypatch.setattr(gateway, "plan_impact", impact(1))
    cs = _supplement(ctx, tmp_path)
    a = apply_change(ctx, cs, source="upload", actor="khanh").item
    monkeypatch.setattr(gateway, "plan_impact", impact(-1))
    b = apply_change(ctx, cs, source="upload", actor="khanh").item
    summary = {"touches": ["a/r1", "b/r1"], "contracts": [{"contract_id": c, "rule_keys": ["a/r1", "b/r1"]}
                                                          for c in ("c1", "c2")]}
    assert a.payload["digest"] == b.payload["digest"] == digest_of(a.payload["diff"], summary)


def test_detected_law_item_applies_and_creates_no_impact_items(ctx, tmp_path):
    iid = _detected(ctx, tmp_path)
    res = _apply_detected(ctx, iid)
    assert res.status == "applied", (res.error, [f.reason for f in res.findings])
    assert res.item.item_id == iid and len(ctx.ws.list(kind="law_change")) == 1
    assert ctx.snapshots.store().document(NEW_KEY) is not None
    assert ctx.ws.list(kind="impact") == []                       # chạy thử: không tạo mục ảnh hưởng
    assert [a.to_state for a in ctx.ws.audit(iid)] == ["detected", "analyzing", "analyzing", "applied"]
    assert res.item.payload["document"]["document_key"] == NEW_KEY      # payload phát hiện giữ nguyên
    assert (ctx.w05_dir / "regression").is_dir() and res.item.payload["gate_report"]


# --- đường giữ -----------------------------------------------------------------------------

def test_pending_op_is_held_and_store_unchanged(ctx, tmp_path):
    iid = _detected(ctx, tmp_path, text=PENDING_TEXT)
    before = _state(ctx)
    res = _apply_detected(ctx, iid)
    assert res.status == "held" and res.release is None and res.snapshot_id is None and res.error is None
    assert res.item.state == "held"
    assert [f.gate for f in res.findings if not f.ok] == ["ops"]
    assert "chờ duyệt" in ctx.ws.audit(iid)[-1].reason
    assert res.item.payload["digest"] and res.item.payload["diff"]
    assert [g["gate"] for g in res.item.payload["gates"] if not g["ok"]] == ["ops"]
    _assert_untouched(ctx, before)


def test_41_ops_held_40_applied(ctx, tmp_path, monkeypatch):
    monkeypatch.setenv("W_AUTO_MAX_OPS", "0")                     # luật mẫu sinh đúng một thao tác
    iid = _detected(ctx, tmp_path)
    before = _state(ctx)
    res = _apply_detected(ctx, iid)
    assert res.status == "held" and [f.gate for f in res.findings if not f.ok] == ["size"]
    _assert_untouched(ctx, before)
    monkeypatch.setenv("W_AUTO_MAX_OPS", "1")
    res = _apply_detected(ctx, _detected(ctx, tmp_path, text=NEW_TEXT + "\n", name="b.json"))
    assert res.status == "applied", [f.reason for f in res.findings]


def test_empty_source_text_held(ctx):
    before = _state(ctx)
    res = apply_change(ctx, _custom(ctx, "empty", _add_empty), source="upload", actor="khanh")
    assert res.status == "held", res.error
    assert [f.gate for f in res.findings if not f.ok] == ["source"]
    assert "rỗng" in ctx.ws.audit(res.item.item_id)[-1].reason
    _assert_untouched(ctx, before)


def test_probe_regression_held(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "run_probes", lambda store, probes, k: {p.probe_id: {"hit": False} for p in probes})
    before = _state(ctx)
    res = apply_change(ctx, _supplement(ctx, tmp_path), source="cli:supplement", actor="tung")
    assert res.status == "held" and [f.gate for f in res.findings if not f.ok] == ["probes"]
    assert "pham-vi" in ctx.ws.audit(res.item.item_id)[-1].reason
    assert res.findings[-1].detail["regressed"] == ["doi-tuong", "pham-vi"]       # không câu nào liên quan KEY2
    _assert_untouched(ctx, before)


def test_auto_apply_off_holds_everything(ctx, tmp_path, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    before = _state(ctx)
    for cs, source in ((ChangeSet("build", {}), "cli:build"), (_supplement(ctx, tmp_path), "upload")):
        res = apply_change(ctx, cs, source=source, actor="tung")
        assert res.status == "held" and res.item.state == "held"
        assert [f.gate for f in res.findings if not f.ok] == ["mode"]
        assert "duyệt tay" in ctx.ws.audit(res.item.item_id)[-1].reason
    _assert_untouched(ctx, before)


def test_every_failing_gate_is_reported(ctx, tmp_path, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    monkeypatch.setenv("W_AUTO_MAX_OPS", "0")
    res = _apply_detected(ctx, _detected(ctx, tmp_path, text=PENDING_TEXT))
    assert [f.gate for f in res.findings if not f.ok] == ["mode", "ops", "size"]
    reason = ctx.ws.audit(res.item.item_id)[-1].reason
    assert all(f.reason in reason for f in res.findings if not f.ok)


# --- điều kiện vào -------------------------------------------------------------------------

def test_unknown_source_and_wrong_item_state_change_nothing(ctx, tmp_path):
    before = _state(ctx)
    with pytest.raises(ValueError, match="Nguồn"):
        apply_change(ctx, ChangeSet("build", {}), source="khác", actor="tung")
    with pytest.raises(ValueError):
        apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor=" ")
    assert ctx.ws.list(kind="law_change") == []
    iid = _detected(ctx, tmp_path)
    ctx.ws.transition(iid, "rejected", actor="tung", action="reject", reason="không liên quan")
    with pytest.raises(ValueError, match="rejected"):
        _apply_detected(ctx, iid)
    assert ctx.ws.get(iid).state == "rejected"
    _assert_untouched(ctx, before)


def test_busy_release_lock_creates_nothing(ctx):
    with ctx.releases.lock():
        with pytest.raises(BusyError):
            apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert ctx.ws.list(kind="law_change") == [] and _orphans(ctx) == []


def test_drift_blocks_gateway(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    iid = _detected(ctx, tmp_path, text=NEW_TEXT + "\n", name="b.json")
    _outside(ctx).write("cli:build", "ai-do", add_second_law)
    before = _state(ctx)
    items = ctx.ws.list(kind="law_change")
    audits = len(ctx.ws.audit())
    with pytest.raises(DriftError):
        apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    with pytest.raises(DriftError):
        _apply_detected(ctx, iid)
    with pytest.raises(DriftError):
        apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert ctx.ws.list(kind="law_change") == items and len(ctx.ws.audit()) == audits
    _assert_untouched(ctx, before)


def test_system_lag_is_recorded_before_diffing(ctx, tmp_path):
    _outside(ctx).write("system:chuyen-doi", "system", add_second_law)
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert res.status == "applied", res.error
    assert res.item.payload["diff"] == []                         # thay đổi của hệ thống không tính cho mục này
    assert [r.reason for r in ctx.releases.list()] == ["bootstrap", "system:chuyen-doi", f"law:{res.item.item_id}"]
    assert ctx.published == [("r-0002", "r-0003")]


# --- lỗi -----------------------------------------------------------------------------------

@pytest.mark.parametrize("exc, text", [(ValueError("văn bản không hợp lệ"), "văn bản không hợp lệ"),
                                       (KeyError("Không có tệp tải lên"), "Không có tệp tải lên")])
def test_business_error_in_fn_is_held_error(ctx, exc, text):
    def fn(svc):
        raise exc
    before = _state(ctx)
    res = apply_change(ctx, _custom(ctx, "bad", fn), source="upload", actor="khanh")
    assert res.status == "error" and res.error == text and res.item.state == "held"
    assert ctx.ws.audit(res.item.item_id)[-1].reason == text and res.findings == []
    _assert_untouched(ctx, before)


def test_unknown_change_type_is_held_error(ctx):
    before = _state(ctx)
    res = apply_change(ctx, ChangeSet("upload", {"upload_id": "u"}), source="upload", actor="khanh")
    assert res.status == "error" and "Không có trình dựng" in res.error and res.item.state == "held"
    _assert_untouched(ctx, before)


@pytest.mark.parametrize("target", ["version_diff", "plan_impact", "check_ops", "check_source", "run_probes",
                                    "write_report", "cached_base_probes"])
def test_unexpected_error_holds_item_and_drops_staging(ctx, tmp_path, monkeypatch, target):
    def boom(*a, **k):
        raise RuntimeError("chỉ mục hỏng")
    monkeypatch.setattr(gateway, target, boom)
    before = _state(ctx)
    res = apply_change(ctx, _supplement(ctx, tmp_path), source="upload", actor="khanh")
    assert res.status == "error" and "chỉ mục hỏng" in res.error and res.release is None
    assert res.item.state == "held" and "chỉ mục hỏng" in ctx.ws.audit(res.item.item_id)[-1].reason
    assert res.item.payload["change_set"]["type"] == "supplement"
    _assert_untouched(ctx, before)


def test_held_write_lock_holds_item_and_propagates(ctx):
    """Người ghi khác đang giữ khóa ghi kho (vd. CLI): mục về `held` (mô tả bằng tiếng Việt) và lỗi được ném lại như
    `DriftError`, để CLI báo "đang có lần cập nhật khác" (mã 2) thay vì coi là lỗi dựng."""
    from rag.legal.snapshots import WriteLockedError

    before = _state(ctx)
    with _outside(ctx).write_lock():
        with pytest.raises(WriteLockedError):
            apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    (item,) = ctx.ws.list(kind="law_change")
    assert item.state == "held" and ctx.ws.audit(item.item_id)[-1].reason == "Đang có lần cập nhật kho khác"
    _assert_untouched(ctx, before)


def test_interrupt_cleans_up_and_propagates(ctx, tmp_path, monkeypatch):
    def stop(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(gateway, "run_probes", stop)
    before = _state(ctx)
    with pytest.raises(KeyboardInterrupt):
        apply_change(ctx, _supplement(ctx, tmp_path), source="upload", actor="khanh")
    assert ctx.ws.list(kind="law_change")[0].state == "held"
    _assert_untouched(ctx, before)


def test_release_failure_rolls_pointer_back(ctx, tmp_path, monkeypatch):
    before = _state(ctx)

    def boom(self, **k):
        raise RuntimeError("đĩa đầy")
    monkeypatch.setattr(ReleaseManager, "create", boom)
    res = apply_change(ctx, _supplement(ctx, tmp_path), source="upload", actor="khanh")
    assert res.status == "error" and "đĩa đầy" in res.error and res.item.state == "held"
    assert res.release is None and "release_id" not in res.item.payload
    _assert_untouched(ctx, before)
    assert ctx.releases.drift() is None


def test_mark_applied_failure_is_retried(ctx, monkeypatch):
    real, failed = ctx.ws.transition, []

    def flaky(item_id, to_state, **kw):
        if to_state == "applied" and not failed:
            failed.append(item_id)
            raise OSError("database is locked")
        return real(item_id, to_state, **kw)
    monkeypatch.setattr(ctx.ws, "transition", flaky)
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert failed and res.status == "applied" and res.item.state == "applied" and len(ctx.releases.list()) == 2
    assert len(ctx.published) == 1


@pytest.mark.parametrize("stuck", ["analyzing", "held"])
def test_published_but_unmarked_item_is_reconciled_not_republished(ctx, monkeypatch, stuck):
    real = ctx.ws.transition

    def broken(item_id, to_state, **kw):
        if to_state == "applied":
            raise OSError("database is locked")
        return real(item_id, to_state, **kw)
    monkeypatch.setattr(ctx.ws, "transition", broken)
    with pytest.raises(OSError):
        apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    monkeypatch.setattr(ctx.ws, "transition", real)
    it = ctx.ws.list(kind="law_change")[0]
    assert it.state == "analyzing" and len(ctx.releases.list()) == 2 and ctx.published == []
    if stuck == "held":                                       # vd. khởi động lại chuyển mục dở sang `held`
        it = ctx.ws.transition(it.item_id, "held", actor="system", action="error", reason="Bị dừng giữa chừng")
        with pytest.raises(ValueError, match="đã được áp dụng"):
            reject_held(ctx, it.item_id, actor="tung", reason="bỏ")
    else:
        with pytest.raises(ValueError, match="đã được áp dụng"):
            apply_held(ctx, it.item_id, actor="tung", digest=it.payload["digest"], note="ok")
    it = ctx.ws.get(it.item_id)
    assert it.state == "applied" and it.release_id == ctx.releases.current().release_id
    assert it.payload["release_id"] == it.release_id and len(ctx.releases.list()) == 2


def test_on_published_runs_after_item_applied_and_its_error_is_only_audited(ctx):
    seen = []

    def hook(old, new):
        seen.append(ctx.ws.list(kind="law_change")[0].state)
        raise RuntimeError("không dựng được chỉ mục")
    ctx.on_published = hook
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert seen == ["applied"] and res.status == "applied" and res.item.state == "applied"
    last = ctx.ws.audit(res.item.item_id)[-1]
    assert last.action == "on_published_error" and "không dựng được chỉ mục" in last.reason
    assert last.to_state == "applied" and ctx.releases.current().release_id == res.release.release_id


def test_staging_is_dropped_even_if_state_store_fails(ctx, tmp_path, monkeypatch):
    """Cổng lỗi rồi kho trạng thái cũng lỗi: vẫn không để lại bản nháp, lỗi thoát ra."""
    def locked():
        raise OSError("database is locked")

    def boom(*a, **k):
        monkeypatch.setattr(ctx.releases, "list", locked)
        raise RuntimeError("chỉ mục hỏng")
    monkeypatch.setattr(gateway, "run_probes", boom)
    before = ctx.snapshots.current().snapshot_id
    with pytest.raises(OSError):
        apply_change(ctx, _supplement(ctx, tmp_path), source="upload", actor="khanh")
    assert _orphans(ctx) == [] and ctx.snapshots.current().snapshot_id == before


def test_audit_failure_after_hook_error_does_not_fail_the_apply(ctx, monkeypatch):
    def hook(old, new):
        raise RuntimeError("lỗi nối tiếp")

    def broken(*a, **k):
        raise OSError("database is locked")
    ctx.on_published = hook
    monkeypatch.setattr(ctx.ws, "log_event", broken)
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert res.status == "applied" and res.item.state == "applied"


# --- kho đổi giữa chừng --------------------------------------------------------------------

def _racing(ctx, monkeypatch, writes):
    """Mỗi lần công bố, trước đó ghi kho từ "tiến trình khác" bằng phần tử kế tiếp của `writes`."""
    real, queue = ctx.releases.publish_release, list(writes)

    def publish(sid, **kw):
        if queue:
            reason, fn = queue.pop(0)
            _outside(ctx).write(reason, "system", fn)
        return real(sid, **kw)
    monkeypatch.setattr(ctx.releases, "publish_release", publish)


def test_stale_staging_is_rebuilt_once_and_applied(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    _racing(ctx, monkeypatch, [("system:test", add_second_law)])
    res = _apply_detected(ctx, iid)
    assert res.status == "applied", res.error
    assert _actions(ctx, iid).count("analyze") == 2 and _orphans(ctx) == []
    assert {NEW_KEY, KEY2} <= doc_keys(ctx.snapshots)
    assert ctx.published == [("r-0002", "r-0003")]


def test_stale_staging_with_different_digest_is_held(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    _racing(ctx, monkeypatch, [("system:test", _rewrite_key("mọi tổ chức", "mọi cơ quan"))])
    res = _apply_detected(ctx, iid)
    assert res.status == "held" and res.release is None and res.item.state == "held"
    assert ctx.ws.audit(iid)[-1].reason == "Kho luật đổi trong lúc xử lý"
    assert [r.reason for r in ctx.releases.list()] == ["bootstrap", "system:test"]
    assert _orphans(ctx) == [] and NEW_KEY not in doc_keys(ctx.snapshots) and ctx.published == []


def test_stale_twice_is_held(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    _racing(ctx, monkeypatch, [("system:a", lambda svc: None), ("system:b", lambda svc: None)])
    res = _apply_detected(ctx, iid)
    assert res.status == "held" and ctx.ws.audit(iid)[-1].reason == "Kho luật đổi trong lúc xử lý"
    assert _actions(ctx, iid).count("analyze") == 2 and _orphans(ctx) == []
    assert NEW_KEY not in doc_keys(ctx.snapshots)


def test_admin_apply_stale_twice_keeps_gates_without_override(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    _racing(ctx, monkeypatch, [("system:a", lambda svc: None), ("system:b", lambda svc: None)])
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "held" and res.item.state == "held" and _orphans(ctx) == []
    assert [g["gate"] for g in res.item.payload["gates"]] == ["mode", "ops", "source", "size", "probes"]
    assert "override" not in res.item.payload and "digest_changed" not in res.item.payload


def test_foreign_write_during_processing_raises_drift_and_holds(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    _racing(ctx, monkeypatch, [("cli:build", add_second_law)])
    with pytest.raises(DriftError):
        _apply_detected(ctx, iid)
    assert ctx.ws.get(iid).state == "held" and _orphans(ctx) == []
    assert ctx.releases.current().release_id == "r-0001" and NEW_KEY not in doc_keys(ctx.snapshots)


def test_stale_error_type_is_what_publish_raises(ctx):
    """Chốt giả định của `_racing`: staging cũ hơn CURRENT -> StaleStagingError."""
    sid = ctx.snapshots.stage("gateway:test", "tung", lambda svc: None).snapshot.snapshot_id
    _outside(ctx).write("system:x", "system", lambda svc: None)
    with pytest.raises(StaleStagingError):
        ctx.releases.publish_release(sid, pack_set_id="set-0000", gate_report=None, reason="law:x", actor="tung",
                                     record=ctx.snapshots.issue_record("x", "d"))


# --- Admin áp dụng tay / từ chối -----------------------------------------------------------

def test_apply_held_with_matching_digest_publishes_and_records_override(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")                   # Admin áp dụng tay vẫn chạy được
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="đã đối chiếu văn bản")
    assert res.status == "applied", res.error
    it = res.item
    assert it.state == "applied" and it.payload["override"] == ["mode"] and "digest_changed" not in it.payload
    assert it.payload["applied_by"] == {"actor": "tung", "note": "đã đối chiếu văn bản"}
    assert res.release.release_id == ctx.releases.current().release_id and res.release.actor == "tung"
    assert not res.release.gate_report["passed"] and res.release.gate_report["override"] == ["mode"]
    last = ctx.ws.audit(it.item_id)[-1]
    assert (last.action, last.actor, last.reason) == ("admin_apply", "tung", "đã đối chiếu văn bản")
    assert ctx.snapshots.store().document(NEW_KEY) is not None and len(ctx.published) == 1


@pytest.mark.parametrize("edits", [{"title": "Tên khác"}, {"issued_on": "2025-01-01"},
                                   {"op_decisions": {"op-không-có": "reject"}}])
def test_apply_held_refuses_when_item_edited_after_admin_viewed_it(ctx, tmp_path, monkeypatch, edits):
    """Digest chỉ phủ phiên bản điều khoản; sửa tiêu đề / ngày ban hành / quyết định thao tác đổi content_version."""
    held = _held(ctx, tmp_path, monkeypatch)
    seen = held.content_version
    edit_law_change(ctx.ws, held.item_id, actor="b", edits=edits, expected_version=seen)
    before = ctx.releases.current().release_id
    with pytest.raises(StaleItemError):
        apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok", expected_version=seen)
    assert ctx.releases.current().release_id == before and ctx.ws.get(held.item_id).state == "held"
    fresh = ctx.ws.get(held.item_id)
    res = apply_held(ctx, held.item_id, actor="tung", digest=fresh.payload["digest"], note="đã xem lại",
                     expected_version=fresh.content_version)
    assert res.status in ("applied", "held", "error")          # đúng bản đã xem thì qua bước kiểm phiên bản (không ném Stale)


def test_apply_held_overrides_failed_ops_gate_and_uses_admin_as_reviewer(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    op = held.payload["op_preview"][0]["operation_id"]
    ctx.ws.transition(held.item_id, "held", actor="huy", action="edit",
                      payload={**held.payload, "edits": {"op_decisions": {op: "approve"}}})
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="đồng ý")
    assert res.status == "applied", res.error
    stored = ctx.snapshots.store().operation(op)
    assert (stored.review_status, stored.reviewer, stored.review_note) == ("approved", "tung", "đồng ý")
    assert res.item.payload["override"] == []


def test_apply_held_after_current_shifted_same_digest_applies(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    assert apply_change(ctx, _supplement(ctx, tmp_path), source="upload", actor="khanh").status == "applied"
    shifted = ctx.snapshots.current().snapshot_id
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "applied", res.error
    assert res.item.payload["base_snapshot_id"] == shifted
    assert {NEW_KEY, KEY2} <= doc_keys(ctx.snapshots)


def test_apply_held_digest_changed_stays_held_with_new_digest(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    shift = _custom(ctx, "shift", _rewrite_key("mọi tổ chức", "mọi cơ quan"))
    assert apply_change(ctx, shift, source="upload", actor="khanh").status == "applied"
    before, hooks = _state(ctx), len(ctx.published)
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "held" and res.release is None and res.error is None
    it = res.item
    assert it.state == "held" and it.payload["digest_changed"] is True
    assert it.payload["digest"] != held.payload["digest"] and it.payload["diff"] != held.payload["diff"]
    assert it.payload["base_snapshot_id"] == before[0] and "override" not in it.payload
    assert [g["gate"] for g in it.payload["gates"]] == ["mode", "ops", "source", "size", "probes"]
    assert ctx.ws.audit(it.item_id)[-1].action == "digest_changed"
    assert _state(ctx) == before and _orphans(ctx) == [] and len(ctx.published) == hooks
    res = apply_held(ctx, it.item_id, actor="tung", digest=it.payload["digest"], note="đã xem bản mới")
    assert res.status == "applied" and "digest_changed" not in res.item.payload


def test_apply_held_impact_changed_stays_held(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    monkeypatch.setattr(gateway, "plan_impact", lambda *a: {
        "touches": [{"rule_key": "a/r1"}], "contracts": [{"contract_id": "c1", "rule_keys": ["a/r1"]}]})
    before = _state(ctx)
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "held" and res.item.payload["digest_changed"]
    _assert_untouched(ctx, before)


def test_failed_rebuild_drops_previous_analysis(ctx, tmp_path, monkeypatch):
    """Dựng lại lỗi: diff / tác động / digest của lần phân tích trước không được còn trên mục."""
    held = _held(ctx, tmp_path, monkeypatch)
    assert held.payload["digest"] and held.payload["diff"] and "impact" in held.payload

    def broken(args):
        raise ValueError("không dựng được")
    monkeypatch.setitem(ctx.builders, "law_item", broken)
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "error" and res.item.state == "held"
    assert not {"diff", "impact", "digest", "gates", "gate_report"} & set(res.item.payload)
    assert res.item.payload["change_set"] and res.item.payload["document"]


def test_apply_held_twice_creates_one_release(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    digest = held.payload["digest"]
    assert apply_held(ctx, held.item_id, actor="tung", digest=digest, note="ok").status == "applied"
    before = _state(ctx)
    with pytest.raises(ValueError, match="Mục đã được áp dụng"):
        apply_held(ctx, held.item_id, actor="tung", digest=digest, note="ok")
    assert _state(ctx) == before and len(before[2]) == 2 and ctx.ws.get(held.item_id).state == "applied"


def test_concurrent_second_apply_is_busy(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    digest, real, second = held.payload["digest"], gateway.run_probes, []

    def probes(*a):
        with pytest.raises(BusyError):
            apply_held(ctx, held.item_id, actor="huy", digest=digest, note="bấm đúp")
        second.append(True)
        return real(*a)
    monkeypatch.setattr(gateway, "run_probes", probes)
    assert apply_held(ctx, held.item_id, actor="tung", digest=digest, note="ok").status == "applied"
    assert second and len(ctx.releases.list()) == 2


def test_apply_held_requires_held_state_and_note(ctx, tmp_path, monkeypatch):
    iid = _detected(ctx, tmp_path)
    with pytest.raises(ValueError, match="detected"):
        apply_held(ctx, iid, actor="tung", digest="x", note="ok")
    held = _held(ctx, tmp_path, monkeypatch, cs=ChangeSet("build", {}))
    before, audits = _state(ctx), len(ctx.ws.audit())
    for kw in ({"actor": "tung", "note": "  "}, {"actor": "", "note": "ok"}):
        with pytest.raises(ValueError):
            apply_held(ctx, held.item_id, digest=held.payload["digest"], **kw)
    assert len(ctx.ws.audit()) == audits
    _assert_untouched(ctx, before)


def test_apply_held_error_keeps_item_held(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    ctx.ws.transition(held.item_id, "held", actor="huy", action="edit",
                      payload={**held.payload, "edits": {"op_decisions": {"khong-co": "reject"}}})
    before = _state(ctx)
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "error" and "khong-co" in res.error and res.item.state == "held"
    assert "gates" not in res.item.payload                        # không để kết quả cổng của lần trước
    _assert_untouched(ctx, before)

    def boom(*a):
        raise RuntimeError("hỏng")
    monkeypatch.setattr(gateway, "plan_impact", boom)
    ctx.ws.transition(held.item_id, "held", actor="huy", action="edit", payload={**res.item.payload, "edits": {}})
    res = apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    assert res.status == "error" and res.item.state == "held"
    _assert_untouched(ctx, before)


def test_edit_with_stale_version_cannot_interrupt_processing(ctx, tmp_path, monkeypatch):
    """Người sửa đang cầm phiên bản cũ không đẩy được mục ra khỏi `analyzing` giữa chừng."""
    from rag.watch.law_flow import edit_law_change
    from rag.watch.store import InvalidTransition, StaleItemError
    held = _held(ctx, tmp_path, monkeypatch)
    real, tried = gateway.run_probes, []

    def probes(*a):
        for version in (held.content_version, ctx.ws.get(held.item_id).content_version):
            with pytest.raises((StaleItemError, InvalidTransition)):
                edit_law_change(ctx.ws, held.item_id, actor="huy", edits={"title": "x"}, expected_version=version)
        with pytest.raises(ValueError, match="analyzing"):
            reject_held(ctx, held.item_id, actor="huy", reason="bỏ")
        tried.append(True)
        return real(*a)
    monkeypatch.setattr(gateway, "run_probes", probes)
    assert apply_held(ctx, held.item_id, actor="tung", digest=held.payload["digest"], note="ok").status == "applied"
    assert tried


def test_reject_held_requires_reason(ctx, tmp_path, monkeypatch):
    held = _held(ctx, tmp_path, monkeypatch)
    before = _state(ctx)
    with pytest.raises(ValueError, match="lý do"):
        reject_held(ctx, held.item_id, actor="tung", reason=" ")
    it = reject_held(ctx, held.item_id, actor="tung", reason="không thuộc phạm vi")
    assert it.state == "rejected" and ctx.ws.audit(it.item_id)[-1].reason == "không thuộc phạm vi"
    with pytest.raises(ValueError):
        apply_held(ctx, it.item_id, actor="tung", digest=held.payload["digest"], note="ok")
    iid = _detected(ctx, tmp_path, text=NEW_TEXT + "\n", name="b.json")
    with pytest.raises(ValueError, match="detected"):
        reject_held(ctx, iid, actor="tung", reason="x")
    assert ctx.ws.get(iid).state == "detected"
    _assert_untouched(ctx, before)


# --- đối chiếu sau sự cố: nối chuỗi sau phát hành chạy nốt; khởi động dọn mục dở ----------------------------------

def _crash_after_release(ctx, monkeypatch) -> str:
    """Bản phát hành đã tạo nhưng mục chưa được ghi `applied` (tiến trình chết), việc sau phát hành chưa chạy."""
    real = ctx.ws.transition

    def broken(item_id, to_state, **kw):
        if to_state == "applied":
            raise OSError("database is locked")
        return real(item_id, to_state, **kw)
    monkeypatch.setattr(ctx.ws, "transition", broken)
    with pytest.raises(OSError):
        apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    monkeypatch.setattr(ctx.ws, "transition", real)
    assert ctx.published == []
    return ctx.ws.list(kind="law_change")[0].item_id


def test_reconcile_runs_the_post_release_work(ctx, monkeypatch):
    item_id = _crash_after_release(ctx, monkeypatch)
    with pytest.raises(ValueError, match="đã được áp dụng"):
        apply_held(ctx, item_id, actor="tung", digest="x", note="ok")
    assert ctx.published == [("r-0001", "r-0002")] and ctx.ws.get(item_id).state == "applied"


def test_reconcile_skips_the_chain_when_the_release_is_superseded(ctx, monkeypatch):
    item_id = _crash_after_release(ctx, monkeypatch)
    ctx.releases.create(legal_snapshot_id=ctx.releases.current().legal_snapshot_id,
                        pack_set_id=ctx.releases.current().pack_set_id, gate_report=None, reason="sau", actor="tung")
    with pytest.raises(ValueError, match="đã được áp dụng"):
        apply_held(ctx, item_id, actor="tung", digest="x", note="ok")
    assert ctx.published == [] and ctx.ws.get(item_id).state == "applied"      # không còn là bản hiện hành
    last = ctx.ws.audit(item_id)[-1]
    assert last.action == "reconcile_skipped" and "không còn là bản hiện hành" in last.reason


def test_reject_held_of_released_item_reconciles_under_lock(ctx, monkeypatch):
    item_id = _crash_after_release(ctx, monkeypatch)
    ctx.ws.transition(item_id, "held", actor="system", action="error", reason="Bị dừng giữa chừng")
    with ctx.releases.lock():                                   # khóa phát hành đang bận: không đối chiếu được
        with pytest.raises(BusyError):
            reject_held(ctx, item_id, actor="tung", reason="bỏ")
    assert ctx.published == [] and ctx.ws.get(item_id).state == "held"
    with pytest.raises(ValueError, match="đã được áp dụng"):
        reject_held(ctx, item_id, actor="tung", reason="bỏ")
    assert ctx.published == [("r-0001", "r-0002")] and ctx.ws.get(item_id).state == "applied"


def test_recover_interrupted_holds_unfinished_and_applies_released(ctx, monkeypatch):
    done = _crash_after_release(ctx, monkeypatch)               # có bản phát hành -> applied + nối chuỗi chạy nốt
    assert ctx.ws.get(done).state == "analyzing"
    lost = ctx.ws.create("law_change", "analyzing", "Tải lên văn bản", {"change_set": {"type": "build", "args": {}}},
                         actor="tung").item_id                  # tiến trình chết khi đang phân tích, chưa phát hành
    assert gateway.recover_interrupted(ctx) == [done, lost]
    assert ctx.ws.get(done).state == "applied" and ctx.published == [("r-0001", "r-0002")]
    item = ctx.ws.get(lost)
    assert item.state == "held" and ctx.ws.audit(lost)[-1].reason == "Bị dừng giữa chừng"
    assert item.payload["change_set"]["type"] == "build"        # change set còn nguyên: Admin áp dụng được
    assert gateway.recover_interrupted(ctx) == []               # một lần


def test_recover_interrupted_skips_when_release_lock_is_busy(ctx):
    lost = ctx.ws.create("law_change", "analyzing", "x", {}, actor="tung").item_id
    with ctx.releases.lock():                                   # tiến trình khác đang chạy thật
        assert gateway.recover_interrupted(ctx) == []
    assert ctx.ws.get(lost).state == "analyzing"


def test_open_context_recovers_interrupted_items(tmp_path):
    from rag.watch import open_context

    mgr = make_manager(tmp_path / "legal")
    first = open_context(tmp_path, llm_factory=lambda: None, contracts=lambda: ContractStore(tmp_path / "contracts"),
                         snapshots=mgr)
    lost = first.ws.create("law_change", "analyzing", "x", {"change_set": {"type": "build", "args": {}}},
                           actor="tung").item_id
    seen = []
    second = open_context(tmp_path, llm_factory=lambda: None, contracts=lambda: ContractStore(tmp_path / "contracts"),
                          snapshots=SnapshotManager(tmp_path / "legal"), builders={"extra": lambda a: (lambda s: None)},
                          on_published=lambda c: (lambda old, new: seen.append(new.release_id)))
    try:
        assert second.ws.get(lost).state == "held" and "extra" in second.builders
        assert second.ws.audit(lost)[-1].reason == "Bị dừng giữa chừng"
        assert second.snapshots.gateway_bound                       # mở bối cảnh = gắn cổng
    finally:
        use_packs_root(None)


# --- cổng truy xuất đóng khi không có chỉ mục (Đợt 3 Task 3/7) ---------------------------------

def test_gateway_without_prepare_hook_holds_with_no_index_reason(ctx):
    from rag.watch.gates import NO_INDEX_REASON
    ctx.prepare_index = None
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert res.status == "held"
    assert [a.reason for a in ctx.ws.audit(res.item.item_id) if a.action == "index_not_ready"] == [NO_INDEX_REASON]


def test_gateway_prepare_raising_never_applies(ctx):
    def boom(sid):
        raise RuntimeError("hết khóa API")

    ctx.prepare_index = boom
    before = _state(ctx)
    res = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert res.status in ("held", "error") and _state(ctx) == before


def test_rollback_without_index_does_not_pass(ctx, tmp_path):
    from rag.watch.gates import NO_INDEX_REASON
    from rag.watch.monitor import rollback_and_verify
    first = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    assert first.status == "applied"
    second = apply_change(ctx, _supplement(ctx, tmp_path), source="cli:supplement", actor="tung")
    assert second.status == "applied"
    ctx.prepare_index = None
    out = rollback_and_verify(ctx, first.release.release_id, actor="tung", reason="thử")
    assert out["probes"]["passed"] is False and out["probes"]["error"] == NO_INDEX_REASON


def test_probe_cache_is_dense_named_and_ignores_old_bm25_cache(ctx):
    from rag.watch.gates import cached_base_probes
    sid = ctx.snapshots.current().snapshot_id
    cache = ctx.w05_dir / "probe_cache"
    cache.mkdir(parents=True, exist_ok=True)
    old = cache / f"{sid}-{ctx.gates.version}.json"
    old.write_text('{"doi-tuong": {"hit": false, "rank": null, "top": ["bm25-cu"]}}', encoding="utf-8")
    out = cached_base_probes(ctx, sid)
    assert "bm25-cu" not in out["doi-tuong"]["top"]
    assert (cache / f"{sid}-{ctx.gates.version}-dense.json").is_file()


def _cache_file(ctx, sid):
    d = ctx.w05_dir / "probe_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{sid}-{ctx.gates.version}-dense.json"


def test_probe_cache_without_method_is_recomputed(ctx):
    from rag.watch.gates import cached_base_probes
    sid = ctx.snapshots.current().snapshot_id
    _cache_file(ctx, sid).write_text('{"doi-tuong": {"hit": false, "rank": null, "top": ["hybrid-cu"]}}', encoding="utf-8")
    out = cached_base_probes(ctx, sid, "hash-64")
    assert "hybrid-cu" not in out["doi-tuong"]["top"]
    data = json.loads(_cache_file(ctx, sid).read_text(encoding="utf-8"))
    assert data["method"] == "dense-article-k4" and data["embedder"] == "hash-64" and "results" in data


def test_probe_cache_other_embedder_is_recomputed(ctx):
    from rag.watch.gates import cached_base_probes
    sid = ctx.snapshots.current().snapshot_id
    first = cached_base_probes(ctx, sid, "hash-64")
    data = json.loads(_cache_file(ctx, sid).read_text(encoding="utf-8"))
    data["results"] = {"doi-tuong": {"hit": False, "rank": None, "top": ["la"]}}
    _cache_file(ctx, sid).write_text(json.dumps(data), encoding="utf-8")
    assert cached_base_probes(ctx, sid, "hash-64")["doi-tuong"]["top"] == ["la"]       # cùng embedder: dùng cache
    data["embedder"] = "model-khac"
    _cache_file(ctx, sid).write_text(json.dumps(data), encoding="utf-8")
    assert cached_base_probes(ctx, sid, "hash-64") == first


def _two_releases(ctx, tmp_path):
    first = apply_change(ctx, ChangeSet("build", {}), source="cli:build", actor="tung")
    second = apply_change(ctx, _supplement(ctx, tmp_path), source="cli:supplement", actor="tung")
    assert first.status == second.status == "applied"
    return first.release.release_id, second.release.release_id


def _boom(sid):
    raise RuntimeError("embedding sập")


@pytest.mark.parametrize("cached", [True, False])
def test_rollback_completes_when_embedding_fails(ctx, tmp_path, cached):
    """Hạ tầng vector lỗi (trước hoặc sau khi RELEASE đổi): rollback vẫn xong, ghi verification passed=False + audit."""
    from rag.watch.monitor import rollback_and_verify
    target, bad = _two_releases(ctx, tmp_path)
    if not cached:
        for f in (ctx.w05_dir / "probe_cache").glob("*.json"):
            f.unlink()
    ctx.prepare_index = _boom
    out = rollback_and_verify(ctx, target, actor="tung", reason="gỡ bản xấu")
    new = ctx.releases.current()
    assert out["release"]["release_id"] == new.release_id and new.release_id not in (target, bad)
    assert out["probes"]["passed"] is False and "embedding sập" in out["probes"]["error"]
    assert ctx.releases.get(new.release_id).notes["verification"]["passed"] is False
    assert [a for a in ctx.ws.audit(f"release:{new.release_id}") if a.action == "rollback"]
