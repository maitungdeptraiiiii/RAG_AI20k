"""W05 Task 2: dựng staging không công bố, công bố sau cổng, khôi phục thành snapshot mới, ghim snapshot."""
import pytest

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


def test_cleanup_keeps_pinned(mgr):
    first = mgr.current().snapshot_id
    mgr.pin(first, "release:r-0001")
    assert first in mgr.pinned()
    for i in range(4):
        mgr.write(f"w{i}", "tung", lambda svc: None)
    removed = mgr.cleanup(keep=1)
    assert first not in removed
    assert KEY in doc_keys(mgr, first)


def test_write_still_publishes(mgr):
    res = mgr.write("cli:build", "tung", add_second_law)
    assert mgr.current().snapshot_id == res.snapshot.snapshot_id
