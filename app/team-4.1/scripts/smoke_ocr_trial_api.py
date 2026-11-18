"""Verify a local OCR staging HTTP API against the pinned bundle, without generation."""

import argparse
import json
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from src.ingestion.export import _atomic_write
from src.ingestion.ocr.trial_store import load_bundle


def run(base_url, bundle, cases_path):
    if urlparse(base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("OCR trial smoke only targets localhost")
    loaded = load_bundle(bundle)
    expected = {c.chunk_id: c for c in loaded.chunks}

    def request(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(
            base_url.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"}
        )
        with urlopen(req, timeout=20) as response:
            return json.load(response)

    info = request("/api/v1/ocr-trial")
    assert info["snapshot_id"] == loaded.manifest["snapshot_id"]
    assert info["num_chunks"] == len(expected) and info["production_ready"] is False
    results = []
    for case in json.loads(cases_path.read_text()):
        response = request(
            "/api/v1/search",
            {
                "query": case["query"],
                "methods": ["bm25"],
                "top_k": 5,
                "filters": {"doc_ids": [case["doc_id"]]},
            },
        )
        hits = response["results"]["bm25"]
        checked = []
        for hit in hits:
            chunk = hit["chunk"]
            assert chunk["doc_id"] == case["doc_id"]
            assert chunk == expected[chunk["chunk_id"]].model_dump(mode="json")
            p = request("/api/v1/ocr-trial/evidence/" + quote(chunk["chunk_id"], safe=""))
            assert p == loaded.provenance[chunk["chunk_id"]]
            checked.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "pdf_page": p["pdf_page"],
                    "printed_page": p["printed_page"],
                    "source_uri": p["source_uri"],
                    "evidence_unit": p["evidence_unit"],
                }
            )
        results.append(
            {
                "id": case["id"],
                "hit": any(
                    c["pdf_page"] in case.get("expected_pdf_pages", [])
                    or c["evidence_unit"] in case.get("expected_evidence_units", [])
                    for c in checked
                ),
                "hits": checked,
            }
        )
    return {
        "snapshot_id": info["snapshot_id"],
        "base_url": base_url,
        "source": "PostgreSQL trial schema via HTTP API",
        "case_count": len(results),
        "expected_page_hits": sum(r["hit"] for r in results),
        "chunk_content_matches_pinned_bundle": True,
        "provenance_matches_pinned_bundle": True,
        "is_quality_eval": False,
        "filter": "explicit doc_id; does not test router",
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18089")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.base_url, args.bundle, args.cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(args.output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"API expected-page hits: {result['expected_page_hits']}/{result['case_count']}")


if __name__ == "__main__":
    main()
