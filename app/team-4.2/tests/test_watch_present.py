"""Chế độ trình diễn: hai bản mẫu trước / sau, chuyển trạng thái = chép bản mẫu ra thư mục mới và trỏ môi trường."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rag.contracts.models import Contract
from rag.contracts.store import ContractStore
from rag.watch import present


def _fake_build(legal_src, out):
    (out / "legal" / "snapshots" / "s1").mkdir(parents=True)
    (out / "legal" / "snapshots" / "s1" / "catalog.sqlite").write_bytes(b"snap")
    (out / "legal" / "catalog.sqlite").write_bytes(b"work")
    (out / "w05").mkdir()
    (out / "w05" / "RELEASE").write_text("r-0001", encoding="utf-8")
    store = ContractStore(out / "contracts")
    c = Contract("demo-low", "demo-low.txt", True, datetime(2026, 1, 1, tzinfo=timezone.utc), "x", [], 0)
    store.add(c, original=b"x", suffix=".txt")
    return {"release": "r-0001"}


def _fake_after(d: Path) -> dict:
    (d / "w05" / "RELEASE").write_text("r-0003", encoding="utf-8")
    return {"law": "Nghị định 293/2025/NĐ-CP", "release": "r-0003", "impacted": ["demo-low"]}


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "present"
    present.prepare(r, tmp_path / "legal", "user_demo", _fake_after, build=_fake_build)
    return r


def test_prepare_builds_before_and_after_and_gives_contracts_to_owner(root):
    assert (root / "before" / "w05" / "RELEASE").read_text(encoding="utf-8") == "r-0001"
    assert (root / "after" / "w05" / "RELEASE").read_text(encoding="utf-8") == "r-0003"
    c = ContractStore(root / "before" / "contracts").get("demo-low")
    assert c.owner_id == "user_demo" and c.filename == present.NAMES["demo-low"]
    info = present.summary(root)
    assert info["release"] == "r-0003" and info["before_release"] == "r-0001" and info["owner"] == "user_demo"


def test_prepare_refuses_non_empty_root(root, tmp_path):
    with pytest.raises(FileExistsError):
        present.prepare(root, tmp_path / "legal", "u", _fake_after, build=_fake_build)


def test_activate_copies_template_and_points_env_without_touching_templates(root):
    env = {}
    st = present.activate(root, "after", environ=env)
    run = Path(st["run"])
    assert run.parent == root / "runs" and run.name == "001-after"
    assert env["W05_DIR"] == str((run / "w05").resolve()) and env["W05_LEGAL_DIR"].endswith("legal")
    (run / "w05" / "RELEASE").write_text("r-0009", encoding="utf-8")          # thao tác trong lúc trình diễn
    again = Path(present.activate(root, "after", environ=env)["run"])
    assert again.name == "002-after" and (again / "w05" / "RELEASE").read_text(encoding="utf-8") == "r-0003"
    assert present.state(root)["state"] == "after"


def test_activate_unknown_state_is_rejected(root):
    with pytest.raises(ValueError):
        present.activate(root, "giua", environ={})


def test_cleanup_keeps_active_run(root):
    a = Path(present.activate(root, "before", environ={})["run"])
    b = Path(present.activate(root, "after", environ={})["run"])
    assert present.cleanup_runs(root, keep=b) == 1 and not a.exists() and b.exists()


def test_snapshot_files_are_hard_linked_but_working_files_are_copied(root):
    run = Path(present.activate(root, "before", environ={})["run"])
    snap = Path("legal/snapshots/s1/catalog.sqlite")
    assert (root / "before" / snap).samefile(run / snap)
    assert not (root / "before" / "legal" / "catalog.sqlite").samefile(run / "legal" / "catalog.sqlite")
    (run / "legal" / "catalog.sqlite").write_bytes(b"changed")
    assert (root / "before" / "legal" / "catalog.sqlite").read_bytes() == b"work"


def test_switch_is_refused_while_a_release_operation_holds_the_lock(root):
    from contextlib import contextmanager
    from rag.watch.store import BusyError
    first = present.activate(root, "before", environ={})

    @contextmanager
    def busy():
        raise BusyError("Đang có thao tác phát hành khác")
        yield

    resets = []
    with pytest.raises(BusyError):
        present.switch(root, "after", lock=busy, reset=lambda: resets.append(1), environ={})
    assert resets == [] and present.state(root)["run"] == first["run"]
    assert sorted(p.name for p in (root / "runs").iterdir()) == ["001-before"]


def test_switch_keeps_previous_run_for_operations_still_finishing_on_it(root):
    from contextlib import nullcontext
    env = {}
    a = Path(present.activate(root, "before", environ=env)["run"])
    b = Path(present.switch(root, "after", lock=nullcontext, reset=lambda: None, environ=env)["run"])
    c = Path(present.switch(root, "before", lock=nullcontext, reset=lambda: None, environ=env)["run"])
    assert not a.exists() and b.exists() and c.exists()
    assert env["W05_DIR"] == str((c / "w05").resolve())
