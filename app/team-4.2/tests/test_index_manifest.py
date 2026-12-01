import shutil
from datetime import date

from rag.index.content_key import content_key
from rag.index.embedder import HashEmbedder
from rag.index.manifest import build_manifest, default_chunker, read_manifest, verify_manifest, write_manifest
from rag.index.vector_index import VectorIndex
from rag.legal.chunks import VersionedChunk
from rag.legal.models import VerificationStatus
from rag.schema import Chunk
from rag.temporal.index import VersionedIndex, _State

EMB = HashEmbedder(dim=16)


def vc(cid, art, text, vf=date(2020, 1, 1), vt=None):
    return VersionedChunk(cid, "d1", art, "s", text, vf, vt, list(VerificationStatus)[0], (), (), (), "b1")


def make_index(chunks):
    idx = VersionedIndex.__new__(VersionedIndex)
    idx.embedder = EMB
    rows = [Chunk(c.chunk_id, c.document_key, "t", None, None, c.section, c.text) for c in chunks]
    dense = VectorIndex(EMB, key_fn=lambda c: content_key(EMB, c.index_text))
    dense.build(rows)
    by_key: dict = {}
    for r in rows:
        by_key.setdefault(dense.key_fn(r), []).append(r.chunk_id)
    idx._state = _State({c.chunk_id: c for c in chunks}, {}, frozenset(), dense,
                        {r.chunk_id: r for r in rows}, {k: tuple(v) for k, v in by_key.items()})
    return idx


def test_manifest_counts_and_diff_vs_parent():
    parent = build_manifest(make_index([vc("a", "A", "aa"), vc("b", "B", "bb")]), "s1", parent=None,
                            chunker=default_chunker())
    child_idx = make_index([vc("a2", "A", "aa"), vc("b2", "B", "bb sửa"), vc("c", "C", "cc")])
    m = build_manifest(child_idx, "s2", parent=parent, chunker=default_chunker())
    assert m["counts"] == {"chunks": 3, "keys": 3, "active": 3}
    assert m["parent_snapshot_id"] == "s1" and m["schema"] == 1
    assert m["diff"]["added"] == ["C"] and m["diff"]["changed"] == ["B"]
    assert m["diff"]["left_active"] == ["B"]
    assert "text" not in m["chunks"][0]


def test_verify_ok_when_dense_covers_all():
    idx = make_index([vc("a", "A", "aa"), vc("b", "B", "bb")])
    assert verify_manifest(build_manifest(idx, "s", parent=None, chunker=default_chunker()), idx) == []


def test_verify_reports_missing_keys():
    idx = make_index([vc("a", "A", "aa"), vc("b", "B", "bb")])
    m = build_manifest(idx, "s", parent=None, chunker=default_chunker())
    m["chunks"][0]["key"] = "khong-co"
    errs = verify_manifest(m, idx)
    assert any("thiếu 1/2" in e for e in errs)


def test_verify_reports_model_mismatch():
    idx = make_index([vc("a", "A", "aa")])
    m = build_manifest(idx, "s", parent=None, chunker=default_chunker())
    m["embed_model"] = "khac"
    assert any("Model" in e for e in verify_manifest(m, idx))


def test_manifest_written_atomically_and_readable_after_snapshot_dir_removed(tmp_path):
    snap = tmp_path / "snap"
    snap.mkdir()
    m = build_manifest(make_index([vc("a", "A", "aa")]), "s9", parent=None, chunker=default_chunker())
    path = write_manifest(tmp_path / "manifests", m)
    shutil.rmtree(snap)
    assert path.name == "s9.json" and read_manifest(tmp_path / "manifests", "s9") == m
    assert list((tmp_path / "manifests").glob("*.tmp")) == []
    assert read_manifest(tmp_path / "manifests", "nope") is None


def test_parent_missing_flag():
    m = build_manifest(make_index([vc("a", "A", "aa")]), "s", parent=None, chunker=default_chunker())
    assert m["diff"] == {"parent_manifest_missing": True} and m["parent_snapshot_id"] is None
    assert m["chunker"]["max_syllables"] == 300
