"""Dedicated OCR staging app: real PostgreSQL readback and existing search route."""

import hashlib
from types import SimpleNamespace
from typing import Literal

from fastapi import FastAPI, HTTPException
from sqlalchemy import select

from src.api.routes.search import search
from src.api.schemas import SearchRequest, SearchResponse
from src.indexing.bm25 import BM25Index
from src.ingestion.ocr.trial_store import evidence, require_trial_schema, state
from src.retrieval.bm25 import BM25Retriever


def create_trial_app(store):
    require_trial_schema(store)
    with store.sessions() as session:
        manifest = session.execute(
            select(state.c.payload).where(state.c.key == "snapshot")
        ).scalar_one()
        provenance = dict(session.execute(select(evidence.c.chunk_id, evidence.c.payload)).all())
    chunks = store.list_chunks(chunk_config_hash=manifest["chunk_config_hash"])
    if len(chunks) != manifest["num_chunks"] or set(provenance) != {c.chunk_id for c in chunks}:
        raise ValueError("Incomplete trial import; API will not publish it")
    documents = {d.doc_id: d for d in store.list_documents()}
    if len(documents) != manifest["num_documents"]:
        raise ValueError("Incomplete document readback")
    for chunk in chunks:
        p = provenance[chunk.chunk_id]
        doc = documents.get(chunk.doc_id)
        if (
            doc is None
            or p["doc_id"] != chunk.doc_id
            or p["pdf_page"] != chunk.page_start
            or p["source_sha256"] != doc.checksum_sha256
            or p["source_uri"] != doc.source_uri
            or p["facts_eligible"]
            or p["excluded_reason"]
            or chunk.model != doc.model
            or p["chunk_text_sha256"] != hashlib.sha256(chunk.text.encode()).hexdigest()
        ):
            raise ValueError("Trial database provenance/content changed")
    index = BM25Index()
    index.rebuild(chunks)
    catalog = {key: doc.model_dump(mode="json") for key, doc in documents.items()}
    services = SimpleNamespace(store=store, retrievers={"bm25": BM25Retriever(index, catalog)})
    app = FastAPI(title="OCR isolated trial — not production")
    app.state.trial_services = services
    app.state.trial_manifest = manifest
    app.state.trial_documents = catalog

    class TrialSearchRequest(SearchRequest):
        methods: list[Literal["bm25"]] = ["bm25"]

    @app.post("/api/v1/search", response_model=SearchResponse)
    def trial_search(req: TrialSearchRequest):
        return search(req, services)

    @app.get("/api/v1/ocr-trial")
    def info():
        return {
            "snapshot_id": manifest["snapshot_id"],
            "num_chunks": len(chunks),
            "production_ready": False,
            "methods": ["bm25"],
            "chat_enabled": getattr(app.state, "trial_chat_enabled", False),
        }

    @app.get("/api/v1/ocr-trial/evidence/{chunk_id}")
    def get_evidence(chunk_id: str):
        if chunk_id not in provenance:
            raise HTTPException(404, "Unknown chunk")
        return provenance[chunk_id]

    return app
