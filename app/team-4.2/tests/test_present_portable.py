"""Đóng gói bộ trình diễn để mang sang máy khác (image Docker): đổi đường dẫn tuyệt đối của máy nguồn, không nhân đôi
snapshot dùng chung giữa các bản mẫu, bỏ thư mục chạy tạm và kho làm việc không dùng lúc chạy."""
import json
import os
import sqlite3
import tarfile
from pathlib import Path

import pytest

from rag.watch import present

BS = chr(92)                                                    # dấu gạch ngược
SRC = BS.join(["C:", "Users", "Admin", "Desktop", "proj", "app", "team-4.2", "data", "team-4.2"])   # máy nguồn


def win(*parts: str) -> str:
    return BS.join([SRC, *parts])


def test_rebase_text_handles_json_escaped_plain_and_forward_slash_paths():
    esc = json.dumps({"p": win("legal", "raw", "nghi-dinh_74", "abc.txt")})              # trong JSON: gạch ngược đôi
    plain = win("w05-present", "after", "w05", "regression", "pack-1", "REPORT.md")
    fwd = "D:/work/proj/data/team-4.2/legal/raw/x/y.txt"
    assert json.loads(present.rebase_text(esc))["p"] == "/app/data/team-4.2/legal/raw/nghi-dinh_74/abc.txt"
    assert present.rebase_text(plain) == "/app/data/team-4.2/w05-present/after/w05/regression/pack-1/REPORT.md"
    assert present.rebase_text(fwd) == "/app/data/team-4.2/legal/raw/x/y.txt"
    assert present.rebase_text("không có đường dẫn nào") == "không có đường dẫn nào"
    two = f'"{win("legal", "a.txt")}" và "{win("legal", "b.txt")}"'
    assert present.rebase_text(two) == '"/app/data/team-4.2/legal/a.txt" và "/app/data/team-4.2/legal/b.txt"'


def test_rebase_text_handles_relative_paths_without_drive_letter():
    rel = BS.join(["data", "team-4.2", "legal", "raw", "luat_75", "abc.txt"])
    esc = json.dumps({"p": rel})
    assert present.rebase_text(rel) == "/app/data/team-4.2/legal/raw/luat_75/abc.txt"
    assert json.loads(present.rebase_text(esc))["p"] == "/app/data/team-4.2/legal/raw/luat_75/abc.txt"
    assert present.rebase_text("data/team-4.2/legal/x.txt") == "/app/data/team-4.2/legal/x.txt"
    assert present.rebase_text("data/team-4.2") == "/app/data/team-4.2"
    assert present.rebase_text("metadata" + BS + "team-4.2" + BS + "x") == "metadata" + BS + "team-4.2" + BS + "x"   # không phải thư mục data


def _sqlite(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE documents (document_key TEXT PRIMARY KEY, payload TEXT)")
    con.execute("INSERT INTO documents VALUES ('k', ?)", (payload,))
    con.commit()
    con.close()


def _raw_payload(*parts: str) -> str:
    return json.dumps({"raw": win(*parts)})


@pytest.fixture
def world(tmp_path):
    """before / after / rolledback; snapshot s1 dùng chung (hard link) giữa cả ba, s2 chỉ có ở after."""
    root = tmp_path / "present"
    for tpl in ("before", "after", "rolledback"):
        (root / tpl / "w05").mkdir(parents=True)
        (root / tpl / "w05" / "RELEASE").write_text("r-0001", encoding="utf-8")
        (root / tpl / "legal").mkdir(parents=True)
        (root / tpl / "legal" / "CURRENT").write_text("s1", encoding="utf-8")
        _sqlite(root / tpl / "legal" / "catalog.sqlite", "work " + SRC)            # kho làm việc: không dùng lúc chạy
        _sqlite(root / tpl / "legal" / "snapshots" / "index.sqlite", "idx " + SRC + BS)
        (root / tpl / "w05" / "replay.json").write_text(_raw_payload("legal", "raw", "x.txt"), encoding="utf-8")
    first = root / "before" / "legal" / "snapshots" / "s1" / "catalog.sqlite"
    _sqlite(first, _raw_payload("legal", "raw", "a.txt"))
    for tpl in ("after", "rolledback"):
        dst = root / tpl / "legal" / "snapshots" / "s1" / "catalog.sqlite"
        dst.parent.mkdir(parents=True)
        os.link(first, dst)
    _sqlite(root / "after" / "legal" / "snapshots" / "s2" / "catalog.sqlite", _raw_payload("legal", "raw", "b.txt"))
    (root / "runs" / "001-before").mkdir(parents=True)
    (root / "runs" / "001-before" / "big.bin").write_bytes(b"x" * 10)
    (root / "ACTIVE").write_text("{}", encoding="utf-8")
    (root / "present.json").write_text(_raw_payload("legal", "raw", "x.txt"), encoding="utf-8")
    return root


def test_export_portable_rebases_dedupes_snapshots_and_skips_runtime_files(world, tmp_path):
    out = tmp_path / "present.tar"
    info = present.export_portable(world, out, tmp_dir=tmp_path / "tmp")
    with tarfile.open(out) as tar:
        names = tar.getnames()
        assert "w05-present/before/w05/RELEASE" in names and "w05-present/present.json" in names
        assert not [n for n in names if "/runs/" in n or n.endswith("ACTIVE") or n.endswith("legal/catalog.sqlite")]
        s1 = {t: tar.getmember(f"w05-present/{t}/legal/snapshots/s1/catalog.sqlite") for t in ("before", "after", "rolledback")}
        assert s1["before"].isreg() and s1["after"].islnk() and s1["rolledback"].islnk()
        assert s1["after"].linkname == "w05-present/before/legal/snapshots/s1/catalog.sqlite"
        assert tar.getmember("w05-present/after/legal/snapshots/s2/catalog.sqlite").isreg()
        data = json.loads(tar.extractfile("w05-present/after/w05/replay.json").read())
        assert data["raw"] == "/app/data/team-4.2/legal/raw/x.txt"
        assert json.loads(tar.extractfile("w05-present/present.json").read())["raw"] == "/app/data/team-4.2/legal/raw/x.txt"
        tar.extractall(tmp_path / "x", filter="fully_trusted")
    snaps = tmp_path / "x" / "w05-present" / "after" / "legal" / "snapshots"
    con = sqlite3.connect(snaps / "s2" / "catalog.sqlite")
    assert json.loads(con.execute("SELECT payload FROM documents").fetchone()[0])["raw"] == "/app/data/team-4.2/legal/raw/b.txt"
    con.close()
    con = sqlite3.connect(snaps / "index.sqlite")
    assert con.execute("SELECT payload FROM documents").fetchone()[0] == "idx /app/data/team-4.2/"
    con.close()
    assert not any("Users" in p.read_text(errors="ignore") for p in (tmp_path / "x").rglob("*.json"))
    assert info["templates"] == ["before", "after", "rolledback"] and info["linked"] == 2


def test_export_portable_leaves_the_source_untouched(world, tmp_path):
    snap = world / "before" / "legal" / "snapshots" / "s1" / "catalog.sqlite"
    before = snap.read_bytes()
    present.export_portable(world, tmp_path / "p.tar", tmp_dir=tmp_path / "tmp")
    assert snap.read_bytes() == before
    assert SRC in (world / "after" / "w05" / "replay.json").read_text(encoding="utf-8").replace(BS * 2, BS)


def test_export_portable_needs_before_and_after(tmp_path):
    (tmp_path / "p" / "before").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        present.export_portable(tmp_path / "p", tmp_path / "x.tar", tmp_dir=tmp_path / "t")
