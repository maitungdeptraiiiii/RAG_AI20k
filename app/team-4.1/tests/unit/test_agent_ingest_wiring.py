"""API ingestion completes indexing when the first upload failed after DB commit."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.api.real import RealIngestService
from src.api.schemas import ContactRequest, IngestMetadata
from src.core.errors import RetrievalError


def test_duplicate_retry_repairs_index_before_reloading_retrieval():
    chunk = object()
    pipeline = Mock()
    pipeline.ingest.return_value = SimpleNamespace(
        status="duplicate",
        document=SimpleNamespace(doc_id="fixture"),
        chunks=[chunk],
        num_pages=1,
        warnings=[],
    )
    indexer, live = Mock(), Mock()
    service = RealIngestService(pipeline, indexer, live)
    indexer.index.side_effect = [RetrievalError("temporary failure"), None]
    meta = IngestMetadata(doc_type="manual")
    with pytest.raises(RetrievalError):
        service.ingest("fixture.md", b"fixture", meta)
    live.reload.assert_not_called()
    reply = service.ingest("fixture.md", b"fixture", meta)
    assert reply.status == "duplicate"
    assert indexer.index.call_count == 2
    indexer.index.assert_called_with([chunk])
    live.reload.assert_called_once()


def test_contact_validates_real_digits_before_it_reaches_storage():
    from pydantic import ValidationError

    assert ContactRequest(name=" Fixture ", phone="0912 345 678").phone == "0912345678"
    with pytest.raises(ValidationError):
        ContactRequest(name="Fixture", phone="0........")
    with pytest.raises(ValidationError):
        ContactRequest(name="   ", phone="0912345678")
