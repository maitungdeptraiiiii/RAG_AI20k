"""The ordinary ingest/export/vector/live-agent path handles native and reviewed OCR together."""

import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from src.api.agent_service import AgentChatService
from src.api.real import LiveRetrievers
from src.api.schemas import AgentChatRequest
from src.core.config import Settings
from src.domain.documents import Document
from src.indexing.vector import VectorIndexer
from src.indexing.vector_store import PgVectorStore
from src.ingestion.ocr.reviewed import REVIEW_LOCK
from src.ingestion.wiring import build_ingestion, make_chunker
from src.storage import tool_models as tm
from src.storage.repositories.tool_data import ToolDataStore
from tests.unit.fakes import FakeEmbedder
from tests.unit.test_agent import ScriptedLLM, _final_json, _search

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[4]


def test_common_pipeline_index_and_agent_share_one_ocr_profile(
    postgres_store, tmp_path, make_document, monkeypatch
):
    entries = json.loads(REVIEW_LOCK.read_text())["documents"]
    if not all((REPO / e["source_pdf"]).exists() for e in entries):
        pytest.skip("Download the three original manual PDFs; no legacy OCR bundle is needed")
    store, engine, _ = postgres_store
    app_dir = REPO / "app/team-4.1"
    settings = Settings(
        _env_file=None,
        database_url=engine.url.render_as_string(hide_password=False),
        data_dir=tmp_path,
        config_path=app_dir / "configs/base.yaml",
        reviewed_ocr=True,
    )
    (tmp_path / "manifest").mkdir()
    shutil.copyfile(
        REPO / "data/team-4.1/manifest/vehicles.yaml", tmp_path / "manifest/vehicles.yaml"
    )

    def no_provider(*args):
        pytest.fail("Ingestion must not construct an external LLM/VLM")

    pipeline = build_ingestion(settings, store, no_provider, describe_figures=False)
    for entry in entries:
        result = pipeline.ingest(
            REPO / entry["source_pdf"],
            Document.model_validate(entry["document"]),
            describe_figures=False,
        )
        assert result.status == "stored"
        excluded = {int(n) for n in entry.get("excluded_pages", {})}
        assert not {c.page_start for c in result.chunks} & excluded
    figures = store.list_figures([entry["document"]["doc_id"] for entry in entries])
    assert len(figures) == 615
    assert all((tmp_path / "processed" / figure.image_path).is_file() for figure in figures)
    assert all(figure.chunk_id is None and figure.vlm_model == "none" for figure in figures)
    first = entries[0]
    repeated = pipeline.ingest(
        REPO / first["source_pdf"],
        Document.model_validate(first["document"]),
        describe_figures=False,
    )
    assert repeated.status == "duplicate"
    assert len(store.list_figures([entry["document"]["doc_id"] for entry in entries])) == 615
    native = tmp_path / "native.md"
    native.write_text("# Native policy\nTài liệu chung để kiểm tra cùng một luồng ingest.")
    pipeline.ingest(
        native, make_document(native, doc_id="native-policy", model=None), describe_figures=False
    )
    chunks = store.list_chunks()
    assert not any("[Đầu trang nguồn:" in chunk.text for chunk in chunks)
    config = make_chunker(settings).config_hash()
    assert len(store.list_documents()) == 4
    assert {c.chunk_config_hash for c in chunks} == {config}

    embedder = FakeEmbedder(dim=1536, model_name="fake/unified-ocr-1536")
    indexer = VectorIndexer(embedder, PgVectorStore(store.sessions, chunk_config_hash=config))
    indexer.index(chunks)
    calls = len(embedder.calls)
    indexer.index(chunks)
    assert len(embedder.calls) == calls
    monkeypatch.setattr("src.retrieval.factory.make_embedder", lambda _: embedder)
    api_settings = settings.model_copy(update={"reviewed_ocr": False})
    live = LiveRetrievers(api_settings, store, make_chunker(api_settings))
    service = AgentChatService(
        settings.model_copy(update={"chunk_config_hash": config}),
        live,
        lambda r: r,
        store.list_figures,
        ToolDataStore(store.sessions).record_trace,
    )
    service._llm = ScriptedLLM(
        _search({"query": "Dung tích xy lanh 1399", "model": "Fadil"}),
        _final_json("answer", "Dung tích xy lanh của Fadil là 1399 cm³ [1]."),
    )
    try:
        answer = service.answer(AgentChatRequest(question="Dung tích xy lanh Fadil bao nhiêu?"))
        assert answer.behavior == "answer"
        assert all(c.chunk.doc_id == "fadil-2019-caec6dfd" for c in answer.context)
        assert any(c.page_start == 204 for c in answer.citations)
        with engine.connect() as connection:
            trace = connection.execute(select(tm.traces.c.payload)).scalar_one()
        assert trace["index"] == config
        assert trace["status"] == "ok"
    finally:
        if live._current is not None:
            live._current.close()
