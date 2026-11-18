"""Real OCR bundle -> PostgreSQL private schema -> existing search API -> provenance."""

import json
import os
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from src.api.ocr_trial import create_trial_app
from src.domain.documents import Chunk
from src.ingestion.ocr.trial_store import evidence, import_bundle, load_bundle
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[4]
BUNDLE = ROOT / "data/team-4.1/processed/corpus-trial/v3"


@pytest.fixture
def ocr_store(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or not BUNDLE.exists():
        pytest.skip("Requires TEST_DATABASE_URL and the locally prepared OCR trial")
    schema = "ocr_trial_test_" + uuid.uuid4().hex
    admin = make_engine(url)
    engine = None
    try:
        with admin.begin() as conn:
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            conn.execute(CreateSchema(schema))
        scoped = (
            make_url(url)
            .update_query_dict({"options": f"-csearch_path={schema},public"})
            .render_as_string(hide_password=False)
        )
        engine = make_engine(scoped)
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT current_schema()").scalar_one() == schema
        monkeypatch.setenv("DATABASE_URL", scoped)
        command.upgrade(Config(str(ROOT / "app/team-4.1/alembic.ini")), "head")
        yield PostgresDocumentStore(make_session_factory(engine)), engine
    finally:
        if engine:
            engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True, if_exists=True))
        admin.dispose()


def test_full_corpus_roundtrip_idempotence_and_search_api(ocr_store):
    store, engine = ocr_store
    first = import_bundle(store, BUNDLE)
    assert first["documents"] == 39 and first["chunks"] == 16128
    second = import_bundle(store, BUNDLE)
    assert set(second["statuses"].values()) == {"duplicate"}
    original = load_bundle(BUNDLE)
    assert {c.chunk_id: c for c in original.chunks} == {c.chunk_id: c for c in store.list_chunks()}
    cases = json.loads(
        (ROOT / "reports/week-03/team-4.1/corpus-handoff-20261118/smoke-cases.json").read_text()
    )
    with TestClient(create_trial_app(store)) as client:
        assert client.get("/api/v1/ocr-trial").json()["snapshot_id"] == first["snapshot_id"]
        assert client.post("/api/v1/search", json={"query": "dầu động cơ"}).status_code == 200
        assert (
            client.post("/api/v1/search", json={"query": "dầu", "methods": ["dense"]}).status_code
            == 422
        )
        for case in cases:
            response = client.post(
                "/api/v1/search",
                json={
                    "query": case["query"],
                    "top_k": 5,
                    "methods": ["bm25"],
                    "filters": {"doc_ids": [case["doc_id"]]},
                },
            )
            assert response.status_code == 200, response.text
            hits = response.json()["results"]["bm25"]
            expected = set(case.get("expected_evidence_units", [])) | {
                f"{case['doc_id']}@p{page}" for page in case.get("expected_pdf_pages", [])
            }
            assert expected and any(
                Chunk.model_validate(h["chunk"]).evidence_units() & expected for h in hits
            ), case["id"]
            for hit in hits:
                chunk = hit["chunk"]
                assert chunk["doc_id"] == case["doc_id"]
                result = client.get(
                    "/api/v1/ocr-trial/evidence/" + quote(chunk["chunk_id"], safe="")
                )
                assert result.status_code == 200
                p = result.json()
                assert p["pdf_page"] == chunk["page_start"]
                assert p["source_uri"] == store.get_document(chunk["doc_id"]).source_uri
                assert p["facts_eligible"] is False
                assert p == original.provenance[chunk["chunk_id"]]
        assert client.get("/api/v1/ocr-trial/evidence/missing").status_code == 404
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT current_schema()")).scalar_one().startswith("ocr_trial_test_")
        )


def test_api_refuses_incomplete_provenance(ocr_store):
    store, engine = ocr_store
    import_bundle(store, BUNDLE)
    with engine.begin() as conn:
        key = conn.execute(evidence.select()).first().chunk_id
        conn.execute(delete(evidence).where(evidence.c.chunk_id == key))
    with pytest.raises(ValueError, match="Incomplete trial import"):
        create_trial_app(store)


def test_import_refuses_public_schema_before_writes(ocr_store):
    store, engine = ocr_store
    with engine.begin() as conn:
        conn.exec_driver_sql("SET search_path TO public")
    try:
        with pytest.raises(ValueError, match="dedicated ocr_trial"):
            import_bundle(store, BUNDLE)
    finally:
        engine.dispose()


def test_api_refuses_modified_database_chunk(ocr_store):
    from sqlalchemy import update

    from src.storage.models import chunks

    store, engine = ocr_store
    import_bundle(store, BUNDLE)
    chunk = store.list_chunks()[0]
    with engine.begin() as conn:
        conn.execute(
            update(chunks)
            .where(chunks.c.chunk_id == chunk.chunk_id)
            .values(text="Changed after import")
        )
    with pytest.raises(ValueError, match="provenance/content changed"):
        create_trial_app(store)


def test_reviewed_chat_uses_real_database_and_saves_trial_trace_without_external_llm(ocr_store):
    from sqlalchemy import select

    from src.api.ocr_trial_chat import enable_trial_chat
    from src.core.config import Settings
    from src.storage import tool_models as tm
    from tests.unit.test_agent import ScriptedLLM, _final_json, _search

    store, engine = ocr_store
    imported = import_bundle(store, BUNDLE)
    app = create_trial_app(store)
    app_dir = ROOT / "app/team-4.1"
    settings = Settings(
        _env_file=None,
        data_dir=ROOT / "data/team-4.1",
        config_path=app_dir / "configs/base.yaml",
    )
    enable_trial_chat(app, store, settings)
    app.state.trial_agent._llm = ScriptedLLM(
        _search({"query": "Dung tích xy lanh 1399", "model": "Fadil"}),
        _final_json("answer", "Dung tích xy lanh của Fadil là 1399 cm³ [1]."),
    )
    with TestClient(app) as client:
        result = client.post(
            "/api/v1/agent/chat",
            json={
                "question": "Fadil có dung tích xy lanh bao nhiêu?",
                "request_id": "local-mock-check",
            },
        )
    assert result.status_code == 200, result.text
    assert result.json()["behavior"] == "answer"
    assert all(c["chunk"]["doc_id"] == "fadil-2019-caec6dfd" for c in result.json()["context"])
    assert all(c["method"] == "bm25" for c in result.json()["context"])
    with engine.connect() as conn:
        trace = conn.execute(select(tm.traces.c.payload)).scalar_one()
    assert trace["snapshot_id"] == imported["snapshot_id"]
    assert trace["request_id"] == "local-mock-check"
    assert trace["trial"] and trace["retrieval_method"] == "bm25"
