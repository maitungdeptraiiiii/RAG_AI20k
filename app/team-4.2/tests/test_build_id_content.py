from dataclasses import replace

from rag.index.embedder import HashEmbedder
from rag.index.vector_index import VectorIndex
from rag.legal.models import Address
from rag.legal.store import _dump
from rag.temporal.index import VersionedIndex

from test_legal_service import BASE, make_service, op_k3

NEW = "3. NOIDUNGMOIDACSUA quy định hoàn toàn khác về biên bản họp"


def _edit_op(svc, **fields):
    op = op_k3(svc)
    with svc.store._conn() as c:
        c.execute("UPDATE operations SET payload=? WHERE operation_id=?",
                  (_dump(replace(op, **fields)), op.operation_id))


def _built(tmp_path, name, **fields):
    svc = make_service(tmp_path / name)
    svc.build_all()
    if fields:
        _edit_op(svc, **fields)
        svc.build_law(BASE)
    return svc


def test_build_id_changes_when_new_text_changes(tmp_path):
    a = _built(tmp_path, "a")
    b = _built(tmp_path, "b", new_text=NEW)
    assert op_k3(a).review_status == op_k3(b).review_status
    assert a.store.latest_build(BASE).build_id != b.store.latest_build(BASE).build_id


def test_build_id_stable_for_identical_inputs(tmp_path):
    a = _built(tmp_path, "a")
    b = _built(tmp_path, "b")
    assert a.store.latest_build(BASE).build_id == b.store.latest_build(BASE).build_id


def test_build_id_covers_other_operation_fields(tmp_path):
    base = _built(tmp_path, "a").store.latest_build(BASE).build_id
    op = op_k3(_built(tmp_path, "o"))
    changes = ({"old_phrase": "cụm cũ khác"}, {"old_text": "văn bản cũ khác"}, {"target": Address("60", "4")},
               {"anchor": Address("60", "2")}, {"operation_type": "REPLACE_TEXT"})
    assert all(getattr(op, k) != v for f in changes for k, v in f.items())
    for i, f in enumerate(changes):
        assert _built(tmp_path, f"x{i}", **f).store.latest_build(BASE).build_id != base


def test_amended_text_same_status_gets_new_vector(tmp_path):
    svc = _built(tmp_path, "a")
    emb = HashEmbedder(dim=64)
    dense = VectorIndex(emb)
    VersionedIndex(svc.store, emb, dense=dense).build()
    _edit_op(svc, new_text=NEW)
    svc.build_law(BASE)
    index = VersionedIndex(svc.store, emb, dense=dense)
    n = sum(len(c) for c in emb.calls)
    index.build()
    assert 0 < sum(len(c) for c in emb.calls) - n < 20
    assert any("NOIDUNGMOIDACSUA" in c.text for c in index.chunks.values())


def test_unchanged_docs_reuse_vectors_after_codeversion_bump(tmp_path):
    svc = _built(tmp_path, "a")
    emb = HashEmbedder(dim=64)
    dense = VectorIndex(emb)
    VersionedIndex(svc.store, emb, dense=dense).build()
    old = svc.store.latest_build(BASE).build_id
    svc.code_version = "legal-bumped"
    svc.build_all()
    assert svc.store.latest_build(BASE).build_id != old
    n = sum(len(c) for c in emb.calls)
    VersionedIndex(svc.store, emb, dense=dense).build()
    assert sum(len(c) for c in emb.calls) == n
