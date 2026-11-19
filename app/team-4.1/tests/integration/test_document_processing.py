"""A new OCR revision replaces only one doc/config and invalidates its old vectors."""

import pytest
from sqlalchemy import insert, select

from src.domain.errors import DocumentConflictError
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.parsers.markdown import MarkdownParser
from src.storage.models import chunk_embeddings, document_processing

pytestmark = pytest.mark.integration


def test_revision_replacement_is_document_scoped_and_transactional(
    postgres_store, tmp_path, make_document
):
    store, engine, _ = postgres_store
    sets = []
    for name in ("ocr-document", "native-document"):
        path = tmp_path / f"{name}.md"
        path.write_text(f"# {name}\nNội dung cũ của {name}.", encoding="utf-8")
        doc = make_document(path, doc_id=name)
        chunks = FixedSizeChunker().chunk(MarkdownParser().parse(path, doc))
        store.write(
            doc, chunks, **({"processing_revision": "v1"} if name == "ocr-document" else {})
        )
        sets.append((doc, chunks))
    with engine.begin() as conn:
        for _, chunks in sets:
            conn.execute(
                insert(chunk_embeddings).values(
                    chunk_id=chunks[0].chunk_id, embedding_model="fake", embedding=[0.0] * 1536
                )
            )
    doc, old = sets[0]
    changed = [old[0].model_copy(update={"text": "Nội dung OCR đã sửa."})]
    with pytest.raises(DocumentConflictError):
        store.write(doc, changed, processing_revision="v1")
    assert store.list_chunks(doc.doc_id) == old
    assert store.write(doc, changed, processing_revision="v2").status == "rechunked"
    assert store.list_chunks(doc.doc_id) == changed
    assert store.list_chunks(sets[1][0].doc_id) == sets[1][1]
    with engine.connect() as conn:
        assert conn.execute(select(chunk_embeddings.c.chunk_id)).scalars().all() == [
            sets[1][1][0].chunk_id
        ]
        assert conn.execute(select(document_processing.c.revision)).scalar_one() == "v2"
    assert store.write(doc, changed, processing_revision="v2").status == "duplicate"
    # Failed insertion rolls back deletion and the recorded revision as one transaction.
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        store.write(doc, [changed[0], changed[0]], processing_revision="v3")
    assert store.list_chunks(doc.doc_id) == changed
    with engine.connect() as conn:
        assert conn.execute(select(document_processing.c.revision)).scalar_one() == "v2"
