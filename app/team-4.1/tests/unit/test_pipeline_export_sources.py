import hashlib
import io
import json
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
import yaml

from scripts.ingest import _upload_document, main
from src.domain.documents import Chunk
from src.domain.ports import DocumentStore
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.errors import IngestionError
from src.ingestion.export import export_snapshot
from src.ingestion.fetchers.http import fetch_source
from src.ingestion.manifest import load_manifest, source_path
from src.ingestion.pipeline import IngestionPipeline


def test_pipeline_commits_chunks_before_return(markdown_file, make_document):
    store = Mock(spec=DocumentStore)
    store.add.return_value = True
    document = make_document(markdown_file)
    result = IngestionPipeline(store, FixedSizeChunker()).ingest(markdown_file, document)
    assert not result.duplicate
    assert result.num_pages == 2
    assert result.chunks
    store.add.assert_called_once_with(document, result.chunks)


def test_duplicate_returns_original_document_and_chunks(markdown_file, make_document):
    store = Mock(spec=DocumentStore)
    original = make_document(markdown_file)
    chunker = FixedSizeChunker()
    first_store = Mock(spec=DocumentStore)
    first_store.add.return_value = True
    original_chunks = IngestionPipeline(first_store, chunker).ingest(markdown_file, original).chunks
    store.add.return_value = False
    store.list_documents.return_value = [original]
    store.list_chunks.return_value = original_chunks
    incoming = original.model_copy(update={"doc_id": "another-id"})
    result = IngestionPipeline(store, FixedSizeChunker(100, 10)).ingest(markdown_file, incoming)
    assert result.duplicate
    assert result.document == original
    assert result.chunks == original_chunks
    assert any("re-chunking" in warning for warning in result.warnings)


def test_invalid_input_never_calls_store(markdown_file, make_document):
    store = Mock(spec=DocumentStore)
    document = make_document(markdown_file, checksum_sha256="0" * 64)
    with pytest.raises(IngestionError, match="Checksum"):
        IngestionPipeline(store, FixedSizeChunker()).ingest(markdown_file, document)
    store.add.assert_not_called()


def test_export_roundtrip_and_stable_snapshot(tmp_path, markdown_file, make_document):
    store = Mock(spec=DocumentStore)
    store.add.return_value = True
    document = make_document(markdown_file)
    chunker = FixedSizeChunker()
    result = IngestionPipeline(store, chunker).ingest(markdown_file, document)
    output = tmp_path / "processed"
    first = export_snapshot([document], result.chunks, chunker, output)
    second = export_snapshot(
        [document],
        list(reversed(result.chunks)),
        chunker,
        output,
        created_at=datetime(2027, 1, 1, tzinfo=UTC),
    )
    assert first["snapshot_id"] == second["snapshot_id"]
    assert second["snapshot_id"].startswith("snap-20261102-")
    payload = (output / "chunks.jsonl").read_bytes()
    assert hashlib.sha256(payload).hexdigest() == second["chunks_sha256"]
    loaded = [Chunk.model_validate_json(line) for line in payload.splitlines()]
    assert loaded == result.chunks
    assert json.loads((output / "snapshot.json").read_text())["num_chunks"] == len(loaded)
    with pytest.raises(IngestionError, match="configs differ"):
        export_snapshot([document], result.chunks, FixedSizeChunker(500, 50), output)
    assert (output / "chunks.jsonl").read_bytes() == payload


def test_manifest_schema_and_duplicate_detection(tmp_path, markdown_file, make_document):
    path = tmp_path / "sources.yaml"
    document = make_document(markdown_file)
    data = document.model_dump(mode="json")
    path.write_text(yaml.safe_dump({"sources": [data]}), encoding="utf-8")
    assert load_manifest(path) == [document]
    assert source_path(tmp_path / "raw", document).name == f"{document.doc_id}.md"
    path.write_text(yaml.safe_dump({"sources": [data, data]}), encoding="utf-8")
    with pytest.raises(IngestionError, match="Duplicate"):
        load_manifest(path)
    path.write_text("sources: {}", encoding="utf-8")
    with pytest.raises(IngestionError, match="list"):
        load_manifest(path)


class DownloadResponse(io.BytesIO):
    def geturl(self):
        return "https://example.test/manual.md"


def test_fetch_checksum_and_atomic_replacement(tmp_path, markdown_file, make_document, monkeypatch):
    payload = markdown_file.read_bytes()
    document = make_document(markdown_file, source_uri="https://example.test/manual.md")
    monkeypatch.setattr(
        "src.ingestion.fetchers.http.urlopen", lambda *a, **kw: DownloadResponse(payload)
    )
    destination = tmp_path / "raw" / "manual.md"
    fetch_source(document, destination)
    assert destination.read_bytes() == payload
    monkeypatch.setattr(
        "src.ingestion.fetchers.http.urlopen", lambda *a, **kw: DownloadResponse(b"wrong content")
    )
    with pytest.raises(IngestionError, match="checksum"):
        fetch_source(document, destination)
    assert destination.read_bytes() == payload
    assert list(destination.parent.iterdir()) == [destination]


def test_fetch_limits_and_disallowed_scheme(tmp_path, markdown_file, make_document, monkeypatch):
    document = make_document(markdown_file, source_uri="https://example.test/manual.md")
    monkeypatch.setattr(
        "src.ingestion.fetchers.http.urlopen", lambda *a, **kw: DownloadResponse(b"a" * 20)
    )
    destination = tmp_path / "download.md"
    with pytest.raises(IngestionError, match="size limit"):
        fetch_source(document, destination, max_bytes=10)
    assert not destination.exists()
    with pytest.raises(IngestionError, match="HTTP"):
        fetch_source(document.model_copy(update={"source_uri": "file:///etc/passwd"}), destination)


def test_upload_defaults_and_missing_metadata(tmp_path, markdown_file):
    metadata = tmp_path / "metadata.yaml"
    metadata.write_text("doc_type: manual\nmodel: VF 8\n", encoding="utf-8")
    document = _upload_document(markdown_file, metadata)
    assert document.doc_id == f"upload-{document.checksum_sha256[:12]}"
    assert document.effective_date is None
    assert document.format == "markdown"
    metadata.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="doc_type"):
        _upload_document(markdown_file, metadata)


def test_cli_missing_database_and_bad_options(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["--export-only", "--env-file", str(tmp_path / "absent.env")]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err
    assert main(["--file", "missing.md"]) == 1
    assert "must be supplied together" in capsys.readouterr().err
