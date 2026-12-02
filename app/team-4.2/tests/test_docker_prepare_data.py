"""Chuẩn bị kho luật di động cho Docker: chỉ snapshot đang công bố, đường dẫn đổi về thư mục trong container."""
import json
import sqlite3
from pathlib import Path

import pytest

from rag.legal.portable import prepare_legal

TARGET = "/app/data/team-4.2/legal"
OLD = "D:\\VINAI\\x\\data\\team-4.2\\legal"


def _store(root: Path) -> Path:
    src = root / "legal"
    (src / "raw" / "a").mkdir(parents=True)
    (src / "raw" / "a" / "1.txt").write_text("Điều 1. A", encoding="utf-8")
    (src / "raw" / "b").mkdir()
    (src / "raw" / "b" / "2.txt").write_text("Điều 1. B", encoding="utf-8")
    (src / "CURRENT").write_text("s2\n", encoding="utf-8")
    for sid in ("s1", "s2"):
        d = src / "snapshots" / sid
        d.mkdir(parents=True)
        con = sqlite3.connect(d / "catalog.sqlite")
        con.execute("create table documents (document_key text primary key, payload text)")
        for key, rel in (("k:a", "raw\\a\\1.txt"), ("k:b", "raw\\b\\2.txt")):
            con.execute("insert into documents values (?, ?)",
                        (key, json.dumps({"document_key": key, "raw_text_path": f"{OLD}\\{rel}",
                                          # payload lớn: UPDATE để lại bytes cũ trong trang trống của SQLite
                                          "sources": [f"{OLD}\\{rel}"] * 300})))
        con.commit()
        con.close()
    con = sqlite3.connect(src / "snapshots" / "index.sqlite")
    con.execute("create table snapshots (seq integer, snapshot_id text, status text, removed_at text)")
    con.executemany("insert into snapshots values (?, ?, 'published', NULL)", [(1, "s1"), (2, "s2")])
    con.commit()
    con.close()
    (src / "supplements" / "sub").mkdir(parents=True)
    (src / "supplements" / "sub" / "report.json").write_text(
        json.dumps({"items": [{"path": f"{OLD}\\raw\\a\\1.txt"}]}), encoding="utf-8")
    (src / "vector-v2").mkdir()
    (src / "vector-v2" / "meta.json").write_text("{}", encoding="utf-8")
    (src / "attachments").mkdir()
    (src / "qa_log.sqlite").write_bytes(b"x")
    (src / "catalog.sqlite").write_bytes(b"legacy")
    (src / "uploads").mkdir()
    (src / "uploads" / "u.txt").write_text("thật", encoding="utf-8")
    return src


def test_prepare_keeps_current_snapshot_and_rebases_paths(tmp_path: Path):
    src = _store(tmp_path)
    out = tmp_path / "out" / "legal"
    result = prepare_legal(src, out, TARGET)

    assert result["snapshot"] == "s2" and result["documents"] == 2 and result["missing"] == []
    assert sorted(p.name for p in (out / "snapshots").iterdir()) == ["index.sqlite", "s2"]
    for gone in ("qa_log.sqlite", "uploads", "catalog.sqlite"):
        assert not (out / gone).exists()
    assert (out / "vector-v2" / "meta.json").exists() and (out / "attachments").is_dir()

    removed = dict(sqlite3.connect(out / "snapshots" / "index.sqlite").execute(
        "select snapshot_id, removed_at is not null from snapshots"))
    assert removed == {"s1": 1, "s2": 0}

    payloads = [json.loads(p) for (p,) in sqlite3.connect(out / "snapshots" / "s2" / "catalog.sqlite").execute(
        "select payload from documents order by document_key")]
    assert [p["raw_text_path"] for p in payloads] == [f"{TARGET}/raw/a/1.txt", f"{TARGET}/raw/b/2.txt"]
    report = json.loads((out / "supplements" / "sub" / "report.json").read_text(encoding="utf-8"))
    assert report["items"][0]["path"] == f"{TARGET}/raw/a/1.txt"
    for f in out.rglob("*"):
        if f.is_file():
            assert b"VINAI" not in f.read_bytes(), f


def test_prepare_reports_missing_raw_files(tmp_path: Path):
    src = _store(tmp_path)
    (src / "raw" / "b" / "2.txt").unlink()
    result = prepare_legal(src, tmp_path / "out" / "legal", TARGET)
    assert result["missing"] == [f"{TARGET}/raw/b/2.txt"]


def test_prepare_refuses_existing_output(tmp_path: Path):
    src = _store(tmp_path)
    out = tmp_path / "out" / "legal"
    prepare_legal(src, out, TARGET)
    with pytest.raises(FileExistsError):
        prepare_legal(src, out, TARGET)
