"""UI trial uses reviewed chunks, physical citations and explicitly labelled BM25."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.ocr_trial_chat import enable_trial_chat
from src.core.config import Settings
from src.core.errors import LLMError
from src.indexing.bm25 import BM25Index
from src.ingestion.ocr.handoff import prepare
from src.ingestion.ocr.trial_store import load_bundle
from src.retrieval.bm25 import BM25Retriever
from tests.unit.test_agent import ScriptedLLM, _final_json, _search
from tests.unit.test_ocr_handoff import fixture_lock

APP = Path(__file__).resolve().parents[2]


@pytest.fixture
def trial(tmp_path, monkeypatch):
    lock = fixture_lock(tmp_path, ["Dung tích xy lanh Fadil 1399 cm³. Công suất 73 kW."])
    prepare(tmp_path, lock, tmp_path / "export")
    bundle = load_bundle(tmp_path / "export")
    documents = {d.doc_id: d.model_dump(mode="json") for d in bundle.documents}
    index = BM25Index()
    index.rebuild(bundle.chunks)
    (tmp_path / "manifest").mkdir()
    (tmp_path / "manifest/vehicles.yaml").write_text(
        "vehicles:\n  - {model: Fadil, group: CUV, aliases: []}\n"
    )
    pdf = tmp_path / "raw/manuals/pdf/test-manual.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"original PDF bytes")
    app = FastAPI()
    app.state.trial_manifest = bundle.manifest
    app.state.trial_documents = documents
    app.state.trial_services = SimpleNamespace(retrievers={"bm25": BM25Retriever(index, documents)})
    traces = []
    monkeypatch.setattr(
        "src.api.ocr_trial_chat.ToolDataStore.record_trace",
        lambda self, tid, payload: traces.append(payload),
    )
    settings = Settings(_env_file=None, data_dir=tmp_path, config_path=APP / "configs/base.yaml")
    enable_trial_chat(app, SimpleNamespace(sessions=None), settings)
    return app, traces, bundle, pdf


def test_reviewed_chat_keeps_citations_trace_and_bm25_identity(trial):
    app, traces, bundle, _ = trial
    app.state.trial_agent._llm = ScriptedLLM(
        _search({"query": "dung tích xy lanh", "model": "Fadil"}),
        _final_json("answer", "Dung tích xy lanh của Fadil là 1399 cm³ [1]."),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/agent/chat", json={"question": "Fadil có dung tích xy lanh bao nhiêu?"}
        )
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["behavior"] == "answer"
    assert answer["citations"][0]["page_start"] == 1
    assert all(c["chunk"]["doc_id"] == "test-manual" for c in answer["context"])
    assert all(c["method"] == "bm25" for c in answer["context"])
    assert traces[0]["snapshot_id"] == bundle.manifest["snapshot_id"]
    assert traces[0]["index"] == bundle.manifest["chunk_config_hash"]
    assert traces[0]["retrieval_method"] == "bm25"


def test_trial_catalog_only_lists_trial_documents_and_validated_pdf(trial):
    app, _, _, pdf = trial
    with TestClient(app) as client:
        data = client.get("/api/v1/catalog/vehicles").json()
        assert [v["model"] for v in data["vehicles"]] == ["Fadil"]
        assert data["warnings"]
        url = data["vehicles"][0]["documents"][0]["file_url"]
        assert client.get(url).content == b"original PDF bytes"
        pdf.write_bytes(b"changed")
        assert client.get(url).status_code == 409
        assert client.get("/api/v1/catalog/documents/unknown").status_code == 404


def test_provider_error_is_sanitized_and_still_traced(trial, monkeypatch):
    app, traces, _, _ = trial
    app.state.trial_agent._llm = object()

    def fail(*args, **kwargs):
        raise LLMError("sensitive-provider-details")

    monkeypatch.setattr("src.api.agent_service.run_agent", fail)
    with TestClient(app) as client:
        response = client.post("/api/v1/agent/chat", json={"question": "Fadil?"})
    assert response.status_code == LLMError.status_code
    assert "sensitive-provider-details" not in response.text
    assert traces[0]["status"] == "error"
