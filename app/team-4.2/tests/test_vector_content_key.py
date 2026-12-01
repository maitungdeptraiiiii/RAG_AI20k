from rag.index.content_key import PASSAGE_TASK, content_key
from rag.index.embedder import HashEmbedder
from rag.index.vector_index import VectorIndex
from rag.schema import Chunk


def _c(cid, text):
    return Chunk(cid, "d", "a.pdf", 1, 1, None, text)


def _index(emb):
    return VectorIndex(emb, key_fn=lambda c: content_key(emb, c.index_text))


def test_content_key_ignores_chunk_id():
    e = HashEmbedder()
    assert content_key(e, "xin chào") == content_key(e, "xin chào")
    assert _c("a", "xin chào").index_text == _c("b", "xin chào").index_text
    assert content_key(e, "xin chào") != content_key(e, "tạm biệt")
    assert content_key(e, "x") != content_key(HashEmbedder(model_id="other"), "x")
    assert PASSAGE_TASK == "retrieval.passage"


def test_build_embeds_each_unique_text_once():
    e = HashEmbedder()
    idx = _index(e)
    chunks = [_c("1", "a"), _c("2", "b"), _c("3", "a"), _c("4", "c"), _c("5", "b")]
    assert idx.build(chunks) == 3
    assert sum(len(c) for c in e.calls) == 3
    assert len(idx) == 3


def test_rebuild_with_new_chunk_ids_embeds_nothing():
    e = HashEmbedder()
    idx = _index(e)
    idx.build([_c("1", "a"), _c("2", "b")])
    n = sum(len(c) for c in e.calls)
    assert idx.build([_c("x", "a"), _c("y", "b")]) == 0
    assert sum(len(c) for c in e.calls) == n


def test_search_returns_keys_and_keys_present():
    e = HashEmbedder()
    idx = _index(e)
    idx.build([_c("1", "alpha beta"), _c("2", "gamma"), _c("3", "delta")])
    keys = {content_key(e, t) for t in ("alpha beta", "gamma", "delta")}
    hits = idx.search("alpha", 3)
    assert {h.chunk_id for h in hits} == keys
    assert idx.keys_present([*keys, "nope"]) == keys
