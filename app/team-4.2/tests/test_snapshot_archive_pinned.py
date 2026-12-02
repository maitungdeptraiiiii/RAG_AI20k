"""Snapshot bị release cũ ghim: vẫn được NÉN (không bao giờ xóa), đọc lại và rollback được."""
from pathlib import Path

import pytest

from rag.rules.loader import use_packs_root
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore
from tests.test_watch_releases import bump_labor, publish_second_law
from tests.w05_helpers import KEY, KEY2, doc_keys, make_manager


@pytest.fixture
def mgr(tmp_path):
    return make_manager(tmp_path / "legal")


@pytest.fixture
def rm(tmp_path, mgr):
    w05 = tmp_path / "w05"
    yield ReleaseManager(w05, mgr, WorkflowStore(w05 / "workflow.sqlite"))
    use_packs_root(None)


def _publish_empty(mgr) -> str:
    staged = mgr.stage("noop", "t", lambda s: None).snapshot.snapshot_id
    return mgr.publish(staged, mgr.issue_record("noop", "d")).snapshot_id


def _pinned_old(mgr, rm):
    """r1 ghim snapshot gốc; sau đó 5 snapshot mới. Trả (id gốc, ids mới)."""
    r1 = rm.current()
    boot = r1.legal_snapshot_id
    assert boot in mgr.pinned()
    return boot, [_publish_empty(mgr) for _ in range(5)]


def test_pinned_old_snapshot_is_archived_not_kept_raw(tmp_path, mgr, rm):
    boot, _ = _pinned_old(mgr, rm)
    removed = mgr.cleanup(keep=1)
    assert boot in removed
    assert not (tmp_path / "legal" / "snapshots" / boot).exists()
    gz = tmp_path / "legal" / "archive" / f"{boot}.sqlite.gz"
    assert gz.is_file() and gz.with_name(gz.name + ".sha256").is_file()
    assert boot in mgr.pinned()


def test_archived_pinned_snapshot_still_readable_for_day_query(mgr, rm):
    boot, _ = _pinned_old(mgr, rm)
    before = [(v.version_id if hasattr(v, "version_id") else str(v))
              for v in mgr.store(boot).versions(KEY)] if hasattr(mgr.store(boot), "versions") else None
    docs_before = doc_keys(mgr, boot)
    assert boot in mgr.cleanup(keep=1)
    assert doc_keys(mgr, boot) == docs_before == {KEY}
    if before is not None:
        after = [(v.version_id if hasattr(v, "version_id") else str(v)) for v in mgr.store(boot).versions(KEY)]
        assert after == before


def test_rollback_to_archived_release_works(tmp_path, mgr, rm):
    r1 = rm.current()
    sid = publish_second_law(mgr)
    ps = rm.new_pack_set(r1.pack_set_id, bump_labor)
    rm.create(legal_snapshot_id=sid, pack_set_id=ps, gate_report={}, reason="t", actor="tung")
    for _ in range(4):
        _publish_empty(mgr)
    assert r1.legal_snapshot_id in mgr.cleanup(keep=1)
    assert not (tmp_path / "legal" / "snapshots" / r1.legal_snapshot_id).exists()
    r3 = rm.rollback(r1.release_id, actor="tung", reason="sai số")
    assert doc_keys(mgr) == {KEY} and KEY2 not in doc_keys(mgr)
    assert r3.legal_snapshot_id == mgr.current().snapshot_id
    assert rm.current().release_id == r3.release_id
    assert (tmp_path / "legal" / "CURRENT").read_text(encoding="utf-8").strip() == r3.legal_snapshot_id


def test_current_and_in_use_never_archived(tmp_path, mgr, rm):
    boot, ids = _pinned_old(mgr, rm)
    removed = mgr.cleanup(keep=1, in_use={boot})
    assert boot not in removed and (tmp_path / "legal" / "snapshots" / boot).exists()
    assert mgr.current().snapshot_id not in removed
    assert not (tmp_path / "legal" / "archive" / f"{boot}.sqlite.gz").exists()


def test_corrupt_archive_keeps_original_folder(tmp_path, mgr, rm, monkeypatch):
    boot, _ = _pinned_old(mgr, rm)
    import rag.legal.snapshots as snaps
    monkeypatch.setattr(snaps, "_gunzip_sha256", lambda p: "0" * 64)      # kiểm lại không khớp
    removed = mgr.cleanup(keep=1)
    assert boot not in removed
    assert (tmp_path / "legal" / "snapshots" / boot / "catalog.sqlite").is_file()
    assert not (tmp_path / "legal" / "archive" / f"{boot}.sqlite.gz").exists()
    assert boot in mgr.pinned()


def test_disk_usage_reports_counts(tmp_path, mgr, rm):
    boot, ids = _pinned_old(mgr, rm)
    u0 = mgr.disk_usage()
    assert u0["n_archived"] == 0 and u0["n_unpacked"] == 6 and u0["unpacked_bytes"] > 0
    assert u0["archived_bytes"] == 0
    removed = mgr.cleanup(keep=1)
    u1 = mgr.disk_usage()
    assert u1["n_archived"] == len(removed) and u1["n_unpacked"] == 6 - len(removed)
    assert u1["archived_bytes"] > 0 and u1["unpacked_bytes"] < u0["unpacked_bytes"]
