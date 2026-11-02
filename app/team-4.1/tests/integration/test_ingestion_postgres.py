import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from scripts.ingest import main
from src.domain.documents import Chunk
from src.domain.ports import DocumentStore
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.pipeline import IngestionPipeline

pytestmark = pytest.mark.integration


def test_store_roundtrip_duplicate_conflict_and_delete(
    postgres_store, markdown_file, make_document
):
    store, _, _ = postgres_store
    assert isinstance(store, DocumentStore)
    document = make_document(markdown_file)
    pipeline = IngestionPipeline(store, FixedSizeChunker())
    result = pipeline.ingest(markdown_file, document)
    assert not result.duplicate
    assert store.get_document(document.doc_id) == document
    assert store.get_chunk(result.chunks[0].chunk_id) == result.chunks[0]
    assert store.list_documents() == [document]
    assert store.list_chunks(document.doc_id) == result.chunks
    assert store.list_chunks("missing") == []
    assert store.get_chunk("missing") is None
    assert store.get_document("missing") is None
    assert pipeline.ingest(markdown_file, document).duplicate
    assert len(store.list_chunks()) == len(result.chunks)
    with pytest.raises(ValueError, match="different content"):
        store.add(document.model_copy(update={"checksum_sha256": "0" * 64}), result.chunks)
    store.delete_doc(document.doc_id)
    assert store.list_documents() == []
    assert store.list_chunks() == []


def test_chunk_insert_failure_rolls_back_document(postgres_store, markdown_file, make_document):
    store, _, _ = postgres_store
    document = make_document(markdown_file)
    from src.ingestion.parsers.markdown import MarkdownParser

    chunks = FixedSizeChunker().chunk(MarkdownParser().parse(markdown_file, document))
    with pytest.raises(IntegrityError):
        store.add(document, [chunks[0], chunks[0]])
    assert store.get_document(document.doc_id) is None
    assert store.list_chunks() == []
    assert store.add(document, chunks)  # The session remains usable after rollback.


def test_concurrent_duplicate_only_inserts_once(postgres_store, markdown_file, make_document):
    store, _, _ = postgres_store
    document = make_document(markdown_file)
    pipeline = IngestionPipeline(store, FixedSizeChunker())
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: pipeline.ingest(markdown_file, document), range(2)))
    assert sorted(r.duplicate for r in results) == [False, True]
    assert len(store.list_documents()) == 1
    assert len(store.list_chunks()) == len(results[0].chunks)


def test_read_snapshot_is_repeatable_read(postgres_store, markdown_file, make_document):
    store, engine, _ = postgres_store
    document = make_document(markdown_file)
    result = IngestionPipeline(store, FixedSizeChunker()).ingest(markdown_file, document)
    assert store.read_snapshot() == ([document], result.chunks)
    with store.sessions() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        assert session.connection().get_isolation_level() == "REPEATABLE READ"
    with engine.connect() as connection:
        assert connection.get_isolation_level() == "READ COMMITTED"


def test_migration_up_down_up(postgres_store):
    _, engine, config = postgres_store
    assert {"documents", "chunks", "alembic_version"} <= set(inspect(engine).get_table_names())
    command.downgrade(config, "base")
    assert "documents" not in inspect(engine).get_table_names()
    command.upgrade(config, "0001")
    assert "chunks" in inspect(engine).get_table_names()


def test_cli_pdf_markdown_and_duplicate_export(postgres_store, tmp_path, pdf_file, markdown_file):
    _, _, _ = postgres_store
    metadata = tmp_path / "metadata.yaml"
    metadata.write_text("doc_type: manual\nmodel: VF 8\n", encoding="utf-8")
    output = tmp_path / "data"
    for path in [pdf_file, markdown_file, markdown_file]:
        assert (
            main(
                [
                    "--file",
                    str(path),
                    "--metadata",
                    str(metadata),
                    "--data-dir",
                    str(output),
                ]
            )
            == 0
        )
    snapshot = json.loads((output / "processed" / "snapshot.json").read_text())
    assert snapshot["num_documents"] == 2
    chunks = [
        Chunk.model_validate_json(line)
        for line in (output / "processed" / "chunks.jsonl").read_text().splitlines()
    ]
    assert any(chunk.page_start == 3 for chunk in chunks)
    assert any(chunk.section_path == ["An toàn"] for chunk in chunks)
    assert snapshot["num_chunks"] == len(chunks)
