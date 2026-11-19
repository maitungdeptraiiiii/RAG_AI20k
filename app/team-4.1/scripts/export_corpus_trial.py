"""Export a validated trial bundle to the existing retrieval/eval snapshot contract."""

import argparse
import json
from pathlib import Path

from src.ingestion.export import export_snapshot
from src.ingestion.ocr.handoff import ReviewChunker
from src.ingestion.ocr.trial_store import load_bundle
from src.retrieval.runfile import load_snapshot


def run(bundle: Path, output: Path):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    loaded = load_bundle(bundle)
    config = loaded.manifest["chunking"]
    chunker = ReviewChunker(
        chunk_size=config["chunk_size"],
        chunk_overlap=config["chunk_overlap"],
        review_identity=config["review_identity"],
    )
    if chunker.config_hash() != loaded.manifest["chunk_config_hash"]:
        raise ValueError("Chunker code/config has drifted from the pinned bundle")
    output.mkdir(parents=True, exist_ok=True)
    meta = export_snapshot(loaded.documents, loaded.chunks, chunker, output)
    readback = load_snapshot(output)
    if {c.chunk_id: c for c in readback.chunks} != {c.chunk_id: c for c in loaded.chunks}:
        raise ValueError("Retrieval snapshot differs from trial bundle")
    return {
        "bundle_snapshot_id": loaded.manifest["snapshot_id"],
        "retrieval_snapshot_id": meta["snapshot_id"],
        "documents": len(loaded.documents),
        "chunks": len(readback.chunks),
        "readback_verified": True,
        "production_ready": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.bundle, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
