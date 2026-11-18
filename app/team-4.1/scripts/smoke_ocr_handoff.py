"""Local BM25/citation smoke checks on an immutable OCR trial; not a labelled quality eval."""

import argparse
import hashlib
import json
from pathlib import Path

from src.domain.documents import Chunk, Document, SearchFilter
from src.indexing.bm25 import BM25Index
from src.ingestion.export import _atomic_write
from src.ingestion.ocr.contract import sha256
from src.retrieval.bm25 import BM25Retriever


def run(bundle: Path, cases_path: Path, top_k: int = 5) -> dict:
    if top_k < 1:
        raise ValueError("top_k must be positive")
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["artifacts_sha256"].items():
        path = (bundle / name).resolve()
        if not path.is_relative_to(bundle.resolve()) or sha256(path) != digest:
            raise ValueError("Trial artifact hash mismatch")

    def rows(name):
        return [
            json.loads(line) for line in (bundle / name).read_text(encoding="utf-8").splitlines()
        ]

    documents = {d["doc_id"]: Document.model_validate(d) for d in rows("documents.jsonl")}
    chunks = [Chunk.model_validate(c) for c in rows("chunks.jsonl")]
    provenance_rows = rows("provenance.jsonl")
    provenance = {p["chunk_id"]: p for p in provenance_rows}
    if len(provenance_rows) != len(provenance) or len(chunks) != manifest["num_chunks"]:
        raise ValueError("Invalid trial cardinality")
    if len({c.chunk_id for c in chunks}) != len(chunks) or set(provenance) != {
        c.chunk_id for c in chunks
    }:
        raise ValueError("Chunk/provenance mismatch")
    for c in chunks:
        p = provenance[c.chunk_id]
        if (
            c.doc_id not in documents
            or p["doc_id"] != c.doc_id
            or p["pdf_page"] != c.page_start
            or c.page_end != c.page_start
            or p["excluded_reason"]
            or p["facts_eligible"]
            or p["chunk_text_sha256"] != hashlib.sha256(c.text.encode("utf-8")).hexdigest()
        ):
            raise ValueError("Unsafe/mismatched trial provenance")
    index = BM25Index()
    index.rebuild(chunks)
    retriever = BM25Retriever(index)
    results = []
    for case in json.loads(cases_path.read_text(encoding="utf-8")):
        if case["doc_id"] not in documents:
            raise ValueError("Case references unknown source")
        matches = retriever.search(case["query"], top_k, SearchFilter(doc_ids=[case["doc_id"]]))
        hits = []
        for match in matches:
            c = match.chunk
            p = provenance[c.chunk_id]
            assert c.doc_id == case["doc_id"]
            hits.append(
                {
                    "chunk_id": c.chunk_id,
                    "pdf_page": c.page_start,
                    "printed_page": p["printed_page"],
                    "rank": match.rank,
                    "source_pdf": p["source_pdf"],
                    "source_uri": p["source_uri"],
                    "evidence_unit": p["evidence_unit"],
                    "review_status": p["review_status"],
                    "warnings": p["warnings"],
                    "excerpt": c.text[:320],
                }
            )
        results.append(
            case
            | {"hit": any(h["pdf_page"] in case["expected_pdf_pages"] for h in hits), "hits": hits}
        )
    return {
        "snapshot_id": manifest["snapshot_id"],
        "method": "bm25",
        "top_k": top_k,
        "filter": "explicit doc_id; does not test question routing",
        "is_quality_eval": False,
        "cases_sha256": sha256(cases_path),
        "case_count": len(results),
        "expected_page_hits": sum(r["hit"] for r in results),
        "citation_provenance_checks": "passed",
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    result = run(args.bundle.resolve(), args.cases.resolve(), args.top_k)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(args.output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        f"Expected-page hits: {result['expected_page_hits']}/{result['case_count']}; "
        "citation checks passed"
    )


if __name__ == "__main__":
    main()
