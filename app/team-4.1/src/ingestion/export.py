"""Export a consistent DB read to JSONL and a reproducible snapshot description."""

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from src.domain.documents import CONTRACT_VERSION, Chunk, Document
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.errors import IngestionError


def _atomic_write(path: Path, content: str) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, mode="w", encoding="utf-8", newline="\n", delete=False
        ) as output:
            temporary = output.name
            output.write(content)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def export_snapshot(
    documents: list[Document],
    chunks: list[Chunk],
    chunker: FixedSizeChunker,
    output_dir: Path,
    *,
    created_at: datetime | None = None,
) -> dict:
    if not documents or not chunks:
        raise IngestionError("Cannot export an empty corpus")
    documents = sorted(documents, key=lambda d: d.doc_id)
    chunks = sorted(chunks, key=lambda c: (c.doc_id, c.chunk_config_hash, c.seq))
    doc_ids = {d.doc_id for d in documents}
    if {c.doc_id for c in chunks} != doc_ids:
        raise IngestionError("Snapshot documents and chunks do not match")
    if any(c.chunk_config_hash != chunker.config_hash() for c in chunks):
        raise IngestionError(
            "Stored chunk configs differ from requested config; export with the original config. "
            "Automatic re-chunking and mixed-config snapshots are outside week-1 scope"
        )
    content = "".join(chunk.model_dump_json() + "\n" for chunk in chunks)
    source_entries = [{"doc_id": d.doc_id, "checksum_sha256": d.checksum_sha256} for d in documents]
    identity = {"documents": source_entries, "chunking": chunker.configuration()}
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:8]
    # Use source acquisition date, not export wall time, to retain IDs across reruns.
    acquisition_date = max(d.retrieved_at.astimezone(UTC).date() for d in documents).strftime(
        "%Y%m%d"
    )
    snapshot_id = f"snap-{acquisition_date}-{digest}"
    result = {
        "snapshot_id": snapshot_id,
        "contract_version": CONTRACT_VERSION,
        "created_at": (created_at or datetime.now(UTC)).isoformat(),
        **identity,
        "chunk_config_hash": chunker.config_hash(),
        "num_documents": len(documents),
        "num_chunks": len(chunks),
        "chunks_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "chunks_file": "chunks.jsonl",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    # Metadata is the completion marker. Readers verify chunks_sha256 during concurrent exports.
    _atomic_write(output_dir / "chunks.jsonl", content)
    _atomic_write(
        output_dir / "snapshot.json", json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    return result
