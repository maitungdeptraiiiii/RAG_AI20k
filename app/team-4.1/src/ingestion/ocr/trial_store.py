"""Import pinned OCR exports into a dedicated PostgreSQL trial schema only."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Column, MetaData, Table, Text, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert

from src.domain.documents import Chunk, Document
from src.ingestion.ocr.contract import sha256
from src.storage.repositories.documents import PostgresDocumentStore

trial_metadata = MetaData()
state = Table(
    "ocr_trial_state",
    trial_metadata,
    Column("key", Text, primary_key=True),
    Column("payload", JSONB, nullable=False),
)
evidence = Table(
    "ocr_trial_evidence",
    trial_metadata,
    Column("chunk_id", Text, primary_key=True),
    Column("payload", JSONB, nullable=False),
)


@dataclass
class TrialBundle:
    manifest: dict
    documents: list[Document]
    chunks: list[Chunk]
    provenance: dict[str, dict]


def load_bundle(bundle: Path) -> TrialBundle:
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("purpose")
        not in {"isolated_ocr_retrieval_trial", "isolated_corpus_retrieval_trial"}
        or manifest.get("production_ready") is not False
    ):
        raise ValueError("Expected an isolated OCR trial")
    required = {"documents.jsonl", "chunks.jsonl", "pages.jsonl", "provenance.jsonl"}
    if set(manifest["artifacts_sha256"]) != required:
        raise ValueError("Incomplete trial artifacts")
    for name, digest in manifest["artifacts_sha256"].items():
        if sha256(bundle / name) != digest:
            raise ValueError("Trial artifact hash mismatch")

    def rows(name):
        return [
            json.loads(line) for line in (bundle / name).read_text(encoding="utf-8").splitlines()
        ]

    docs = [Document.model_validate(v) for v in rows("documents.jsonl")]
    chunks = [Chunk.model_validate(v) for v in rows("chunks.jsonl")]
    prov_rows = rows("provenance.jsonl")
    prov = {v["chunk_id"]: v for v in prov_rows}
    if not docs or not chunks:
        raise ValueError("Trial must contain documents and chunks")
    by_doc = {d.doc_id: d for d in docs}
    if len(docs) != len(by_doc) or len(docs) != manifest["num_documents"]:
        raise ValueError("Duplicate/missing documents")
    if len(chunks) != manifest["num_chunks"] or len({c.chunk_id for c in chunks}) != len(chunks):
        raise ValueError("Duplicate/missing chunks")
    if len(prov_rows) != len(prov) or set(prov) != {c.chunk_id for c in chunks}:
        raise ValueError("Chunk/provenance mismatch")
    page_rows = rows("pages.jsonl")
    pages = {p.get("source_unit", f"{p['doc_id']}@p{p['pdf_page']}"): p for p in page_rows}
    if len(pages) != len(page_rows) or len(pages) != manifest["num_pages"]:
        raise ValueError("Duplicate/missing source pages")
    for c in chunks:
        d = by_doc.get(c.doc_id)
        p = prov[c.chunk_id]
        unit = next(iter(c.evidence_units()))
        page = pages.get(unit)
        if d is None or page is None or page["excluded_reason"] or p["excluded_reason"]:
            raise ValueError("Unknown/excluded chunk source")
        if any(
            getattr(c, k) != getattr(d, k) for k in ("model", "model_year", "doc_type", "language")
        ):
            raise ValueError("Chunk metadata mismatch")
        if (
            p["doc_id"] != c.doc_id
            or p["pdf_page"] != c.page_start
            or p["evidence_unit"] != unit
            or c.page_end != c.page_start
            or p["source_sha256"] != d.checksum_sha256
            or p["source_uri"] != d.source_uri
            or p["facts_eligible"] is not False
            or p["independent_approval"] != "pending"
            or p["chunk_text_sha256"] != hashlib.sha256(c.text.encode()).hexdigest()
            or c.chunk_config_hash != manifest["chunk_config_hash"]
        ):
            raise ValueError("Unsafe/mismatched provenance")
    return TrialBundle(manifest, docs, chunks, prov)


def require_trial_schema(store):
    with store.sessions() as session:
        schema = session.execute(text("SELECT current_schema()")).scalar_one()
    if not re.fullmatch(r"ocr_trial_[a-z0-9_]+", schema or ""):
        raise ValueError("Import requires a dedicated ocr_trial_* schema")
    return schema


def import_bundle(store: PostgresDocumentStore, bundle: Path) -> dict:
    loaded = load_bundle(bundle)  # Validate before any DB write.
    schema = require_trial_schema(store)
    trial_metadata.create_all(store.sessions.kw["bind"])
    with store.sessions() as session:
        previous = session.execute(
            select(state.c.payload).where(state.c.key == "snapshot")
        ).scalar_one_or_none()
    if previous and previous != loaded.manifest:
        raise ValueError("Schema already belongs to another trial snapshot")
    if {d.doc_id for d in store.list_documents()} - {d.doc_id for d in loaded.documents}:
        raise ValueError("Trial schema contains unrelated documents")
    statuses = {}
    for doc in loaded.documents:
        statuses[doc.doc_id] = store.write(
            doc, [c for c in loaded.chunks if c.doc_id == doc.doc_id]
        ).status
    actual = store.list_chunks(chunk_config_hash=loaded.manifest["chunk_config_hash"])
    if {c.chunk_id: c for c in actual} != {c.chunk_id: c for c in loaded.chunks}:
        raise ValueError("DB readback differs from pinned OCR chunks")
    with store.sessions.begin() as session:
        for chunk_id, payload in loaded.provenance.items():
            session.execute(
                insert(evidence)
                .values(chunk_id=chunk_id, payload=payload)
                .on_conflict_do_update(
                    index_elements=[evidence.c.chunk_id], set_={"payload": payload}
                )
            )
        session.execute(
            insert(state)
            .values(key="snapshot", payload=loaded.manifest)
            .on_conflict_do_update(index_elements=[state.c.key], set_={"payload": loaded.manifest})
        )
    return {
        "schema": schema,
        "snapshot_id": loaded.manifest["snapshot_id"],
        "documents": len(loaded.documents),
        "chunks": len(actual),
        "statuses": statuses,
        "readback_verified": True,
    }
