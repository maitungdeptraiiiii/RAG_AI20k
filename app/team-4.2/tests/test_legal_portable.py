"""Kho luật di động (Docker / máy khác): mang theo vector-v2 (chat luật cần), không mang `vector` cũ (không còn dùng)."""
import json
import sqlite3
from pathlib import Path

from rag.legal.portable import prepare_legal


def _legal(root: Path) -> Path:
    snap = root / "snapshots" / "s1"
    snap.mkdir(parents=True)
    con = sqlite3.connect(snap / "catalog.sqlite")
    con.execute("CREATE TABLE documents (document_key TEXT PRIMARY KEY, payload TEXT)")
    con.commit()
    con.close()
    con = sqlite3.connect(root / "snapshots" / "index.sqlite")
    con.execute("CREATE TABLE snapshots (snapshot_id TEXT, removed_at TEXT)")
    con.execute("INSERT INTO snapshots VALUES ('s1', NULL)")
    con.commit()
    con.close()
    (root / "CURRENT").write_text("s1", encoding="utf-8")
    for name in ("raw", "vector", "vector-v2"):
        (root / name).mkdir()
        (root / name / "f.bin").write_bytes(b"x")
    return root


def test_portable_copy_carries_vector_v2_and_not_the_old_vector_dir(tmp_path):
    out = tmp_path / "out"
    prepare_legal(_legal(tmp_path / "src"), out, "/app/data/team-4.2/legal")
    assert (out / "vector-v2" / "f.bin").is_file() and (out / "raw" / "f.bin").is_file()
    assert not (out / "vector").exists()
