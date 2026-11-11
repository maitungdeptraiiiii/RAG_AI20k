import pytest

from src.core.errors import RetrievalError
from src.domain.ports import Indexer
from src.indexing.vector import VectorIndexer
from tests.unit.fakes import FakeEmbedder, FakeVectorStore, load_chunks


def _setup():
    embedder = FakeEmbedder()
    store = FakeVectorStore()
    return embedder, store, VectorIndexer(embedder, store)


def test_implements_indexer_protocol():
    assert isinstance(_setup()[2], Indexer)


def test_index_embeds_all_new_chunks():
    embedder, store, indexer = _setup()
    chunks = load_chunks()
    indexer.index(chunks)
    assert store.existing_ids(embedder.model_name) == {c.chunk_id for c in chunks}
    assert sum(len(call) for call in embedder.calls) == len(chunks)


def test_reindex_skips_existing_without_api_call():
    embedder, _, indexer = _setup()
    chunks = load_chunks()
    indexer.index(chunks)
    embedder.calls.clear()
    indexer.index(chunks)
    assert embedder.calls == []


def test_only_new_chunks_are_embedded():
    embedder, _, indexer = _setup()
    chunks = load_chunks()
    indexer.index(chunks[:10])
    embedder.calls.clear()
    indexer.index(chunks)
    assert embedder.calls == [[c.text for c in sorted(chunks[10:], key=lambda c: c.chunk_id)]]


def test_duplicate_input_embedded_once():
    embedder, _, indexer = _setup()
    chunk = load_chunks()[0]
    indexer.index([chunk, chunk])
    assert embedder.calls == [[chunk.text]]


class DroppingEmbedder(FakeEmbedder):
    def embed_documents(self, texts):
        return super().embed_documents(texts)[:-1]


def test_vector_count_mismatch_writes_nothing():
    embedder = DroppingEmbedder()
    store = FakeVectorStore()
    with pytest.raises(RetrievalError, match="vector cho"):
        VectorIndexer(embedder, store).index(load_chunks())
    assert store.existing_ids(embedder.model_name) == set()


def test_delete_doc_then_reindex_embeds_again():
    embedder, store, indexer = _setup()
    chunks = load_chunks()
    indexer.index(chunks)
    indexer.delete_doc("fx-vf6-warranty-vi")
    removed = [c for c in chunks if c.doc_id == "fx-vf6-warranty-vi"]
    assert not store.existing_ids(embedder.model_name) & {c.chunk_id for c in removed}
    embedder.calls.clear()
    indexer.index(chunks)
    assert sum(len(call) for call in embedder.calls) == len(removed)


def test_changed_text_is_reembedded_and_returned():
    embedder, store, indexer = _setup()
    chunks = load_chunks()
    indexer.index(chunks)
    embedder.calls.clear()
    edited = chunks[0].model_copy(update={"text": "nội dung đã sửa"})
    indexer.index([edited, *chunks[1:]])
    assert embedder.calls == [["nội dung đã sửa"]]
    assert store.get_chunks(embedder.model_name)[edited.chunk_id] == edited
