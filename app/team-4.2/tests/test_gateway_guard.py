"""W05 Đợt 2 Task 3: ghi ngoài cổng bị chặn; công bố + tạo bản phát hành trong một bước có hoàn tác; kho lệch bản phát
hành được báo, không tự nhận (trừ thay đổi do hệ thống)."""
import sqlite3

import pytest

from rag.legal.snapshots import (GatewayRecord, GatewayRequiredError, SnapshotManager, StaleStagingError,
                                 WriteLockedError)
from rag.rules.loader import packs_root, use_packs_root
from rag.watch.releases import DriftError, ReleaseManager
from rag.watch.store import WorkflowStore
from tests.w05_helpers import KEY, KEY2, add_second_law, doc_keys, make_manager


@pytest.fixture
def mgr(tmp_path):
    return make_manager(tmp_path / "legal")


@pytest.fixture
def rm(tmp_path, mgr):
    w05 = tmp_path / "w05"
    yield ReleaseManager(w05, mgr, WorkflowStore(w05 / "workflow.sqlite"))
    use_packs_root(None)


def _outside(mgr) -> SnapshotManager:
    """Tiến trình khác chưa gắn cổng, cùng thư mục kho (CLI cũ, sửa tay)."""
    return SnapshotManager(mgr.legal_dir)


def _stage(mgr, fn=add_second_law) -> str:
    return mgr.stage("gateway:test", "tung", fn).snapshot.snapshot_id


def _publish(rm, sid, item="law_change-0001"):
    return rm.publish_release(sid, pack_set_id=rm.current().pack_set_id, gate_report={"passed": True},
                              reason=f"law:{item}", actor="tung", record=rm.snapshots.issue_record(item, "d" * 64))


def _state(rm):
    return rm.snapshots.current().snapshot_id, rm.current().release_id, [r.release_id for r in rm.list()]


# --- chặn ghi ngoài cổng -----------------------------------------------------------------

def test_write_after_bind_raises(mgr):
    mgr.bind_gateway()
    before, count = mgr.current().snapshot_id, len(mgr.list())
    ran = []
    with pytest.raises(GatewayRequiredError):
        mgr.write("upload:u1", "khanh", ran.append)
    assert mgr.current().snapshot_id == before and len(mgr.list()) == count and not ran


def test_publish_without_record_raises(mgr):
    mgr.bind_gateway()
    before = mgr.current().snapshot_id
    sid = _stage(mgr)
    with pytest.raises(GatewayRequiredError):
        mgr.publish(sid)
    assert mgr.current().snapshot_id == before and mgr.get(sid).status == "validated"


def test_publish_with_foreign_token_raises(mgr):
    mgr.bind_gateway()
    before = mgr.current().snapshot_id
    sid = _stage(mgr)
    other = _outside(mgr)
    other.bind_gateway()
    for record in (GatewayRecord("x", "d", object()), other.issue_record("x", "d")):
        with pytest.raises(GatewayRequiredError):
            mgr.publish(sid, record)
        with pytest.raises(GatewayRequiredError):
            mgr.restore(before, "rollback:test", "tung", record)
    assert mgr.current().snapshot_id == before and mgr.get(sid).status == "validated"


def test_restore_without_record_raises_before_building(mgr):
    first = mgr.current().snapshot_id
    mgr.write("add", "tung", add_second_law)
    mgr.bind_gateway()
    current, count = mgr.current().snapshot_id, len(mgr.list())
    with pytest.raises(GatewayRequiredError):
        mgr.restore(first, "rollback:test", "tung")
    assert mgr.current().snapshot_id == current and len(mgr.list()) == count


def test_unbound_manager_still_writes_like_before(mgr):
    assert not mgr.gateway_bound
    with pytest.raises(GatewayRequiredError):
        mgr.issue_record("x", "d")
    written = mgr.write("cli:build", "tung", add_second_law).snapshot
    assert mgr.current().snapshot_id == written.snapshot_id and written.gateway_item is None
    sid = _stage(mgr, lambda svc: None)
    assert mgr.publish(sid).status == "published"
    assert mgr.restore(written.snapshot_id, "rollback:test", "tung").status == "published"


def test_bind_is_idempotent_and_record_goes_to_ledger(mgr):
    mgr.bind_gateway()
    record = mgr.issue_record("law_change-0001", "abc")
    mgr.bind_gateway()
    assert mgr.gateway_bound
    published = mgr.publish(_stage(mgr), record)
    assert (published.gateway_item, published.gateway_digest) == ("law_change-0001", "abc")
    restored = mgr.restore(published.snapshot_id, "rollback:r-0001", "tung", mgr.issue_record("rollback:r-0001", "def"))
    assert (restored.gateway_item, restored.gateway_digest) == ("rollback:r-0001", "def")


def test_old_index_gets_ledger_columns(mgr):
    """Index tạo bởi code cũ (chưa có cột sổ) mở lại được, dữ liệu giữ nguyên, mở nhiều lần không lỗi."""
    current = mgr.current().snapshot_id
    index = mgr.legal_dir / "snapshots" / "index.sqlite"
    conn = sqlite3.connect(index)
    try:
        with conn:
            conn.execute("ALTER TABLE snapshots DROP COLUMN gateway_item")
            conn.execute("ALTER TABLE snapshots DROP COLUMN gateway_digest")
    finally:
        conn.close()
    for _ in range(2):
        again = SnapshotManager(mgr.legal_dir)
        assert again.current().snapshot_id == current and again.current().gateway_item is None


def test_unpublish_only_under_write_lock_and_only_last_publish(mgr):
    first = mgr.current().snapshot_id
    mgr.bind_gateway()
    second = mgr.publish(_stage(mgr), mgr.issue_record("a", "1")).snapshot_id
    with pytest.raises(RuntimeError, match="khóa ghi"):
        mgr.unpublish(second, back_to=first, reason="x")
    third = mgr.publish(_stage(mgr, lambda svc: None), mgr.issue_record("b", "2")).snapshot_id
    with mgr.write_lock():
        with pytest.raises(ValueError):
            mgr.unpublish(second, back_to=first, reason="x")        # không còn là bản đang công bố
        with pytest.raises(ValueError):
            mgr.unpublish(third, back_to=first, reason="x")         # không phải cha của nó
        mgr.unpublish(third, back_to=second, reason="lỗi giữa chừng")
    assert mgr.current().snapshot_id == second
    assert mgr.get(third).status == "failed" and mgr.get(third).error == "lỗi giữa chừng"


def test_write_lock_excludes_other_writers(mgr):
    with mgr.write_lock():
        with mgr.write_lock():                  # cùng luồng: dùng lại
            pass
        with pytest.raises(WriteLockedError):
            _outside(mgr).write("cli:build", "t", lambda svc: None)
    _outside(mgr).write("cli:build", "t", lambda svc: None)


def test_failed_pointer_write_leaves_staging_failed(mgr, monkeypatch):
    mgr.bind_gateway()
    before = mgr.current().snapshot_id
    sid = _stage(mgr)
    monkeypatch.setattr(mgr, "_write_pointer", lambda s: (_ for _ in ()).throw(OSError("đĩa đầy")))
    with pytest.raises(OSError):
        mgr.publish(sid, mgr.issue_record("a", "1"))
    assert mgr.current().snapshot_id == before and mgr.get(sid).status == "failed"


# --- công bố + bản phát hành một bước -----------------------------------------------------

def test_release_manager_binds_gateway(rm, mgr):
    assert mgr.gateway_bound
    with pytest.raises(GatewayRequiredError):
        mgr.write("upload:u1", "khanh", add_second_law)


def test_publish_release_creates_release_and_moves_current(rm, mgr):
    first = rm.current()
    sid = _stage(mgr)
    with rm.lock():
        rel = _publish(rm, sid)
    assert rel.parent_release_id == first.release_id and rel.legal_snapshot_id == sid
    assert rel.reason == "law:law_change-0001" and rel.actor == "tung" and rel.gate_report == {"passed": True}
    assert mgr.current().snapshot_id == sid and rm.current() == rel and rm.drift() is None
    assert sid in mgr.pinned() and mgr.get(sid).gateway_item == "law_change-0001"


def test_first_publish_release_bootstraps_on_old_snapshot(rm, mgr):
    """Chưa có con trỏ RELEASE: bản gốc phải gắn với kho TRƯỚC khi công bố."""
    before = mgr.current().snapshot_id
    sid = _stage(mgr)
    rel = rm.publish_release(sid, pack_set_id="set-0000", gate_report=None, reason="law:x", actor="tung",
                             record=mgr.issue_record("x", "d"))
    assert [r.legal_snapshot_id for r in rm.list()] == [before, sid] and rel.release_id == "r-0002"


def test_failure_in_create_rolls_current_back(rm, mgr, monkeypatch):
    first = rm.current()
    before = _state(rm)
    sid = _stage(mgr)

    def boom(self, **kwargs):
        assert mgr.current().snapshot_id == sid                    # đã công bố rồi mới lỗi
        raise RuntimeError("đứt giữa chừng")
    monkeypatch.setattr(ReleaseManager, "create", boom)
    with pytest.raises(RuntimeError, match="đứt giữa chừng"):
        _publish(rm, sid)
    assert _state(rm) == before and rm.current() == first and rm.drift() is None
    failed = mgr.get(sid)
    assert failed.status == "failed" and "đứt giữa chừng" in failed.error
    monkeypatch.undo()
    rel = _publish(rm, _stage(mgr), item="law_change-0002")       # lần sau chạy bình thường
    assert rel.parent_release_id == first.release_id and mgr.current().snapshot_id == rel.legal_snapshot_id
    assert KEY2 in doc_keys(mgr)


def test_failure_writing_release_pointer_leaves_no_ghost_release(rm, mgr, monkeypatch):
    rm.current()
    before, packs = _state(rm), packs_root()
    sid = _stage(mgr)
    monkeypatch.setattr(rm, "_write_pointer", lambda rid: (_ for _ in ()).throw(OSError("đĩa đầy")))
    with pytest.raises(OSError):
        _publish(rm, sid)
    assert _state(rm) == before and packs_root() == packs and mgr.get(sid).status == "failed"


def test_publishing_same_staging_twice_keeps_the_first_release(rm, mgr):
    sid = _stage(mgr)
    rel = _publish(rm, sid)
    with pytest.raises(StaleStagingError):
        _publish(rm, sid)
    assert mgr.current().snapshot_id == sid and mgr.get(sid).status == "published"
    assert rm.current() == rel and len(rm.list()) == 2


def test_publish_release_without_valid_record_changes_nothing(rm, mgr):
    rm.current()
    before = _state(rm)
    sid = _stage(mgr)
    with pytest.raises(GatewayRequiredError):
        rm.publish_release(sid, pack_set_id="set-0000", gate_report=None, reason="law:x", actor="tung",
                           record=GatewayRecord("x", "d", object()))
    assert _state(rm) == before and mgr.get(sid).status == "validated"


def test_publish_release_refuses_to_absorb_foreign_write(rm, mgr):
    """Staging dựng trên kho đã bị ghi ngoài cổng: công bố nó là tự nhận thay đổi đó -> từ chối."""
    rm.current()
    _outside(mgr).write("cli:build", "khanh", add_second_law)
    before = _state(rm)
    sid = _stage(mgr, lambda svc: None)
    with pytest.raises(DriftError):
        _publish(rm, sid)
    assert _state(rm) == before and mgr.get(sid).status == "validated"


def test_rollback_failure_in_create_rolls_current_back(rm, mgr, monkeypatch):
    first = rm.current()
    _publish(rm, _stage(mgr))
    before = _state(rm)
    monkeypatch.setattr(ReleaseManager, "create", lambda self, **k: (_ for _ in ()).throw(RuntimeError("đứt")))
    with pytest.raises(RuntimeError, match="đứt"):
        rm.rollback(first.release_id, actor="tung", reason="sai số")
    assert _state(rm) == before and KEY2 in doc_keys(mgr) and rm.drift() is None
    assert mgr.list()[0].status == "failed"


def test_rollback_publishes_with_its_own_record(rm, mgr):
    first = rm.current()
    _publish(rm, _stage(mgr))
    rel = rm.rollback(first.release_id, actor="tung", reason="sai số")
    snap = mgr.get(rel.legal_snapshot_id)
    assert snap.gateway_item == f"rollback:{first.release_id}" and len(snap.gateway_digest) == 64
    assert mgr.current().snapshot_id == rel.legal_snapshot_id and doc_keys(mgr) == {KEY}


# --- lệch bản phát hành ------------------------------------------------------------------

def test_drift_reported_not_adopted(rm, mgr):
    rel = rm.current()
    assert rm.drift() is None
    outside = _outside(mgr).write("upload:luồng cũ", "khanh", add_second_law).snapshot.snapshot_id
    expected = {"current": outside, "release_snapshot": rel.legal_snapshot_id, "reason": "upload:luồng cũ",
                "actor": "khanh"}
    assert rm.drift() == expected
    assert rm.record_system("migration") is None and rm.activate() == rel
    assert rm.drift() == expected and [r.release_id for r in rm.list()] == [rel.release_id]
    message = str(DriftError(rm.drift()))
    assert outside in message and "rollback" in message


def test_rollback_resolves_drift(rm, mgr):
    rel = rm.current()
    _outside(mgr).write("cli:build", "khanh", add_second_law)
    new = rm.rollback(rel.release_id, actor="tung", reason="bỏ ghi ngoài cổng")
    assert rm.drift() is None and new.legal_snapshot_id == mgr.current().snapshot_id and doc_keys(mgr) == {KEY}


def test_drift_without_release_pointer_creates_nothing(rm):
    assert rm.drift() is None and rm.record_system("migration") is None and rm.list() == []


@pytest.mark.parametrize("reason, label", [("migration", "migration"), ("system:dọn kho", "dọn kho")])
def test_system_migration_becomes_system_release(rm, mgr, reason, label):
    rel = rm.current()
    sid = _outside(mgr).write(reason, "system", lambda svc: None).snapshot.snapshot_id
    assert rm.drift() is None
    new = rm.record_system(label)
    assert new.reason == f"system:{label}" and new.actor == "system" and new.legal_snapshot_id == sid
    assert new.parent_release_id == rel.release_id and new.pack_set_id == rel.pack_set_id
    assert rm.current() == new and rm.record_system(label) is None and len(rm.list()) == 2


def test_activate_records_system_release(rm, mgr):
    rm.current()
    sid = _outside(mgr).write("migration", "system", lambda svc: None).snapshot.snapshot_id
    rel = rm.activate()
    assert rel.reason == "system:migration" and rel.legal_snapshot_id == sid and rm.current() == rel
    assert packs_root() == rm.pack_dir(rel.pack_set_id)
    assert rm.activate() == rel and len(rm.list()) == 2


def test_activate_while_releasing_records_nothing(rm, mgr):
    rel = rm.current()
    _outside(mgr).write("migration", "system", lambda svc: None)
    with rm.lock():
        assert rm.activate() == rel
    assert len(rm.list()) == 1


def test_migration_on_top_of_foreign_write_stays_drift(rm, mgr):
    """Snapshot hệ thống đè lên ghi ngoài cổng không được "rửa" thay đổi đó thành release hệ thống."""
    rel = rm.current()
    outside = _outside(mgr)
    outside.write("cli:build", "khanh", add_second_law)
    top = outside.write("migration", "system", lambda svc: None).snapshot.snapshot_id
    assert rm.drift() == {"current": top, "release_snapshot": rel.legal_snapshot_id, "reason": "cli:build",
                          "actor": "khanh"}
    assert rm.record_system("migration") is None and len(rm.list()) == 1


# --- CURRENT không nối tiếp snapshot của bản phát hành --------------------------------------

def _rewind_to_bootstrap(mgr, bootstrap: str) -> str:
    """Con trỏ bị sửa tay về snapshot gốc."""
    (mgr.legal_dir / "CURRENT").write_text(bootstrap + "\n", encoding="utf-8")
    return bootstrap


def _lose_pointer_and_bootstrap_again(mgr, bootstrap: str) -> str:
    """Mất file CURRENT: lần khởi tạo sau dựng một snapshot bootstrap mới (không có cha)."""
    (mgr.legal_dir / "CURRENT").unlink()
    again = _outside(mgr).current()
    assert again.snapshot_id != bootstrap and again.reason == "bootstrap" and again.parent_id is None
    return again.snapshot_id


def _migrate_after_losing_pointer(mgr, bootstrap: str) -> str:
    _lose_pointer_and_bootstrap_again(mgr, bootstrap)
    return _outside(mgr).write("migration", "system", lambda svc: None).snapshot.snapshot_id


@pytest.mark.parametrize("break_pointer, reason", [
    (_rewind_to_bootstrap, "bootstrap"), (_lose_pointer_and_bootstrap_again, "bootstrap"),
    (_migrate_after_losing_pointer, "migration")])
def test_current_not_descending_from_release_is_drift(rm, mgr, break_pointer, reason):
    bootstrap = rm.current().legal_snapshot_id
    served = _publish(rm, _stage(mgr))
    current = break_pointer(mgr, bootstrap)
    expected = {"current": current, "release_snapshot": served.legal_snapshot_id, "reason": reason, "actor": "system"}
    assert rm.drift() == expected
    assert rm.record_system(reason) is None and rm.activate() == served          # không âm thầm đổi luật đang phục vụ
    assert rm.current() == served and len(rm.list()) == 2
    with pytest.raises(DriftError):
        _publish(rm, _stage(mgr, lambda svc: None), item="law_change-0002")
    new = rm.rollback(served.release_id, actor="tung", reason="đưa con trỏ về đúng")
    assert rm.drift() is None and new.legal_snapshot_id == mgr.current().snapshot_id and KEY2 in doc_keys(mgr)


def test_first_activation_creates_baseline_release_without_drift(rm, mgr):
    rel = rm.activate()
    assert (rel.release_id, rel.reason, rel.legal_snapshot_id) == ("r-0001", "bootstrap", mgr.current().snapshot_id)
    assert rm.drift() is None and rm.activate() == rel and len(rm.list()) == 1


# --- ghim của bản phát hành tạo dở ----------------------------------------------------------

def test_failed_create_removes_its_pin_only(rm, mgr, monkeypatch):
    first = rm.current()
    sid = _stage(mgr)
    monkeypatch.setattr(rm, "_write_pointer", lambda rid: (_ for _ in ()).throw(OSError("đĩa đầy")))
    with pytest.raises(OSError):
        _publish(rm, sid)
    assert mgr.get(sid).status == "failed" and sid not in mgr.pinned()
    with pytest.raises(OSError):                    # tạo dở trên snapshot đang có bản phát hành khác ghim
        rm.create(legal_snapshot_id=first.legal_snapshot_id, pack_set_id=first.pack_set_id, gate_report=None,
                  reason="t", actor="tung")
    assert mgr.pinned() == {first.legal_snapshot_id}
