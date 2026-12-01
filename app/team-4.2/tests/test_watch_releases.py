"""W05 Task 4: bản phát hành = snapshot luật + bộ gói; bộ gói mới phải nạp được; rollback tạo bản mới mang nội dung cũ."""
from pathlib import Path

import pytest

from rag.rules.loader import PACKS_ROOT, load_pack, packs_root, use_packs_root
from rag.rules.model import CatalogError
from rag.watch.releases import ReleaseManager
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


def publish_second_law(mgr) -> str:
    """Thêm văn bản thứ hai qua cổng (kho đã gắn cổng: không còn `write`)."""
    staged = mgr.stage("add", "tung", add_second_law).snapshot.snapshot_id
    return mgr.publish(staged, mgr.issue_record("add", "digest")).snapshot_id


def bump_labor(d: Path) -> None:
    p = d / "labor" / "pack.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace('version: "0.1"', 'version: "0.2"'), encoding="utf-8")


def test_bootstrap_release(rm, mgr):
    r = rm.current()
    assert r.release_id == "r-0001" and r.parent_release_id is None
    assert r.legal_snapshot_id == mgr.current().snapshot_id and r.pack_set_id == "set-0000"
    assert r.legal_snapshot_id in mgr.pinned() and r.packs["labor"] == "0.1"
    assert (rm.pack_dir("set-0000") / "labor" / "concepts.yaml").is_file()
    assert rm.current().release_id == "r-0001"        # gọi lại không tạo thêm


def test_new_pack_set_validates(rm):
    def broken(d: Path) -> None:
        (d / "labor" / "concepts.yaml").write_text("concepts: [", encoding="utf-8")
    with pytest.raises(CatalogError):
        rm.new_pack_set("set-0000", broken)
    assert not rm.pack_dir("set-0001").exists()
    good = rm.new_pack_set("set-0000", bump_labor)
    assert good != "set-0000" and load_pack("labor", root=rm.pack_dir(good)).version == "0.2"


def test_create_activates_and_pins(rm, mgr):
    r1 = rm.current()
    sid = publish_second_law(mgr)
    ps = rm.new_pack_set(r1.pack_set_id, bump_labor)
    r2 = rm.create(legal_snapshot_id=sid, pack_set_id=ps, gate_report={"passed": True}, reason="test", actor="tung")
    assert r2.parent_release_id == r1.release_id and r2.packs["labor"] == "0.2"
    assert rm.current() == r2 and [r.release_id for r in rm.list()] == ["r-0001", "r-0002"]
    assert packs_root() == rm.pack_dir(ps) and sid in mgr.pinned()


def test_rollback_restores_snapshot_content_and_packs(rm, mgr):
    r1 = rm.current()
    sid = publish_second_law(mgr)
    ps = rm.new_pack_set(r1.pack_set_id, bump_labor)
    rm.create(legal_snapshot_id=sid, pack_set_id=ps, gate_report={}, reason="t", actor="tung")
    assert KEY2 in doc_keys(mgr)
    r3 = rm.rollback(r1.release_id, actor="tung", reason="sai số")
    assert r3.pack_set_id == r1.pack_set_id and r3.legal_snapshot_id == mgr.current().snapshot_id
    assert r3.legal_snapshot_id != r1.legal_snapshot_id
    assert doc_keys(mgr, r3.legal_snapshot_id) == doc_keys(mgr, r1.legal_snapshot_id) == {KEY}
    assert packs_root() == rm.pack_dir(r1.pack_set_id)
    assert r3.reason.startswith("rollback:r-0001") and r3.rolled_back_to == "r-0001"


def test_activate_reads_pointer(tmp_path, mgr):
    w05 = tmp_path / "w05"
    rm1 = ReleaseManager(w05, mgr, WorkflowStore(w05 / "workflow.sqlite"))
    r1 = rm1.current()
    ps = rm1.new_pack_set(r1.pack_set_id, bump_labor)
    rm1.create(legal_snapshot_id=r1.legal_snapshot_id, pack_set_id=ps, gate_report=None, reason="t", actor="tung")
    use_packs_root(None)
    rm2 = ReleaseManager(w05, mgr, WorkflowStore(w05 / "workflow.sqlite"))
    rm2.activate()
    try:
        assert packs_root() == rm2.pack_dir(ps)
    finally:
        use_packs_root(None)
    assert packs_root() == PACKS_ROOT
