"""W05 Task 2: dựng staging không công bố, công bố sau cổng, khôi phục thành snapshot mới, ghim snapshot."""
import shutil
import sqlite3

import pytest

from rag.legal import snapshots as snapshots_mod
from rag.legal.snapshots import StaleStagingError
from tests.w05_helpers import KEY, KEY2, add_second_law, doc_keys, make_manager


@pytest.fixture
def mgr(tmp_path):
    return make_manager(tmp_path)


def test_stage_does_not_move_current(mgr):
    before = mgr.current().snapshot_id
    res = mgr.stage("w05:test", "tung", add_second_law)
    assert res.snapshot.status == "validated"
    assert mgr.current().snapshot_id == before
    assert KEY2 in doc_keys(mgr, res.snapshot.snapshot_id) and KEY2 not in doc_keys(mgr)
    published = mgr.publish(res.snapshot.snapshot_id)
    assert published.status == "published" and published.published_at is not None
    assert mgr.current().snapshot_id == res.snapshot.snapshot_id


def test_publish_rejects_stale_parent(mgr):
    staged = mgr.stage("a", "tung", add_second_law).snapshot
    mgr.write("other", "khanh", lambda svc: None)
    current = mgr.current().snapshot_id
    with pytest.raises(StaleStagingError):
        mgr.publish(staged.snapshot_id)
    assert mgr.current().snapshot_id == current


def test_publish_requires_validated(mgr):
    with pytest.raises(StaleStagingError):
        mgr.publish(mgr.current().snapshot_id)


def test_discard_marks_failed(mgr):
    staged = mgr.stage("a", "tung", add_second_law).snapshot
    mgr.discard(staged.snapshot_id, "bị chặn bởi cổng regression")
    got = mgr.get(staged.snapshot_id)
    assert got.status == "failed" and "cổng" in (got.error or "")


def test_restore_creates_newer_copy(mgr):
    first = mgr.current()
    mgr.write("change", "tung", add_second_law)
    assert KEY2 in doc_keys(mgr)
    restored = mgr.restore(first.snapshot_id, "rollback:test", "tung")
    assert restored.status == "published" and restored.seq > first.seq
    assert restored.snapshot_id != first.snapshot_id
    assert mgr.current().snapshot_id == restored.snapshot_id
    assert doc_keys(mgr) == doc_keys(mgr, first.snapshot_id) == {KEY}
    assert restored.reason == "rollback:test"


def test_cleanup_archives_pinned_but_keeps_data(mgr):
    first = mgr.current().snapshot_id
    mgr.pin(first, "release:r-0001")
    assert first in mgr.pinned()
    for i in range(4):
        mgr.write(f"w{i}", "tung", lambda svc: None)
    removed = mgr.cleanup(keep=1)
    assert first in removed and first in mgr.pinned()
    assert KEY in doc_keys(mgr, first)                  # đọc lại được (giải nén theo nhu cầu)


def test_write_still_publishes(mgr):
    res = mgr.write("cli:build", "tung", add_second_law)
    assert mgr.current().snapshot_id == res.snapshot.snapshot_id


# --- race giữa `store()` và `cleanup` ----------------------------------------------------

def _old_archived(mgr) -> str:
    """Snapshot cũ nhất đã bị `cleanup` nén và dọn thư mục."""
    first = mgr.current().snapshot_id
    for i in range(4):
        mgr.write(f"w{i}", "tung", add_second_law if i == 0 else lambda svc: None)
    assert first in mgr.cleanup(keep=1)
    assert not mgr.get(first).catalog_path.parent.exists()
    return first


def _cleanup_just_before_open(monkeypatch, folder, before=lambda: None):
    """Giả lập `cleanup` của tiến trình khác dọn thư mục SAU bước kiểm tồn tại, ngay trước khi mở kho (một lần)."""
    real = snapshots_mod.LegalStore
    done = []

    def racing(path, *args, **kwargs):
        if not done:
            done.append(True)
            before()
            shutil.rmtree(folder)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(snapshots_mod, "LegalStore", racing)


def test_store_never_creates_empty_catalog_when_cleanup_removes_folder(mgr, monkeypatch):
    first = _old_archived(mgr)
    assert doc_keys(mgr, first) == {KEY}                    # thư mục có lại từ archive, đúng bản gốc
    folder = mgr.get(first).catalog_path.parent
    assert folder.is_dir()
    _cleanup_just_before_open(monkeypatch, folder)
    assert doc_keys(mgr, first) == {KEY}                    # bị dọn đúng lúc mở -> giải nén lại, không tạo kho rỗng
    monkeypatch.undo()
    assert doc_keys(mgr, first) == {KEY}


def test_open_store_does_not_recreate_removed_catalog(mgr):
    first = _old_archived(mgr)
    store = mgr.store(first)
    mgr.get(first).catalog_path.unlink()                    # thư mục còn, file kho mất (dọn dở)
    with pytest.raises(sqlite3.OperationalError):
        store.documents()
    assert not mgr.get(first).catalog_path.exists()
    assert doc_keys(mgr, first) == {KEY}


def test_store_unknown_dir_raises_not_empty(mgr):
    first = _old_archived(mgr)
    path = mgr.get(first).catalog_path
    for f in mgr.archive_dir.glob(f"{first}.*"):
        f.unlink()
    with pytest.raises(FileNotFoundError):
        mgr.store(first)
    assert not path.exists()


def test_store_removed_before_open_without_archive_raises(mgr, monkeypatch):
    first = _old_archived(mgr)
    mgr.store(first)
    path = mgr.get(first).catalog_path
    _cleanup_just_before_open(monkeypatch, path.parent,
                              before=lambda: [f.unlink() for f in mgr.archive_dir.glob(f"{first}.*")])
    with pytest.raises(FileNotFoundError):
        mgr.store(first)
    assert not path.exists()


# --- race giữa `restore()` và `cleanup` --------------------------------------------------

def _cleanup_just_before_copy(monkeypatch, source, remove):
    """Giả lập `cleanup` (không giữ khoá ghi) dọn snapshot nguồn ngay trước khi `restore` chép nó (một lần)."""
    real = snapshots_mod._copy_sqlite
    done = []

    def racing(src, dst):
        if src == source and not done:
            done.append(True)
            remove()
        return real(src, dst)
    monkeypatch.setattr(snapshots_mod, "_copy_sqlite", racing)
    return done


@pytest.mark.parametrize("whole_folder", [False, True])
def test_restore_never_publishes_empty_catalog_when_source_is_cleaned(mgr, monkeypatch, whole_folder):
    first = _old_archived(mgr)
    path = mgr.get(first).catalog_path
    done = _cleanup_just_before_copy(monkeypatch, path,
                                     lambda: shutil.rmtree(path.parent) if whole_folder else path.unlink())
    restored = mgr.restore(first, "rollback:test", "tung")
    assert done and mgr.current().snapshot_id == restored.snapshot_id
    assert doc_keys(mgr) == {KEY}                           # giải nén lại rồi chép, không phải kho rỗng


def test_restore_source_gone_for_good_raises_and_keeps_current(mgr, monkeypatch):
    first = _old_archived(mgr)
    path = mgr.get(first).catalog_path
    current = mgr.current().snapshot_id

    def remove():
        path.unlink()
        for f in mgr.archive_dir.glob(f"{first}.*"):
            f.unlink()
    _cleanup_just_before_copy(monkeypatch, path, remove)
    with pytest.raises(FileNotFoundError):
        mgr.restore(first, "rollback:test", "tung")
    assert mgr.current().snapshot_id == current and not path.exists()
    assert mgr.list()[0].status == "failed"
