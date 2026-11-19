"""Audit an OCR bundle's identity, source coordinates and artifacts (not text accuracy)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from src.ingestion.ocr.contract import atomic_json, checkpoint_valid, sha256
from src.ingestion.ocr.runner import identity


def audit(source: Path, bundle: Path, require_complete: bool = False) -> dict:
    import pymupdf

    config = json.loads((bundle / "config.json").read_text(encoding="utf-8"))
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    state = json.loads((bundle / "run-state.json").read_text(encoding="utf-8"))
    if config["source_sha256"] != sha256(source):
        raise ValueError("Source checksum mismatch")
    if state["status"] not in {"partial_draft", "complete_draft"}:
        raise ValueError("The last run did not finish successfully")
    key = identity(config)
    if manifest["run_identity"] != key or manifest["doc_id"] != config["doc_id"]:
        raise ValueError("Manifest identity mismatch")
    count = 0
    warnings = {}
    with pymupdf.open(source) as document:
        if len(document) != manifest["pages_expected"]:
            raise ValueError("Source page count mismatch")
        for row in manifest["pages"]:
            number = row["pdf_page"]
            if not 1 <= number <= len(document):
                raise ValueError("Page outside source")
            folder = bundle / "pages" / f"pdf-{number:03}"
            if not checkpoint_valid(folder, key, number):
                raise ValueError(f"Invalid artifact/checkpoint on PDF page {number}")
            record = json.loads((folder / "page.json").read_text(encoding="utf-8"))
            if (
                record["doc_id"] != config["doc_id"]
                or record["source_sha256"] != config["source_sha256"]
            ):
                raise ValueError("Cross-document page metadata")
            for part in record["parts"]:
                for line in part["lines"]:
                    x0, y0, x1, y1 = line["bbox_pdf_points"]
                    bounds = document[number - 1].rect
                    if not (
                        -2 <= x0 < x1 <= bounds.width + 2 and -2 <= y0 < y1 <= bounds.height + 2
                    ):
                        raise ValueError(f"Line coordinates outside PDF page {number}")
            header = (folder / "READY.md").read_text(encoding="utf-8").split("## Text", 1)[0]
            for target in re.findall(r"\]\(([^)]+)\)", header):
                if not (folder / target).is_file():
                    raise ValueError(f"Broken review link on PDF page {number}: {target}")
            for flag in record["warnings"]:
                warnings[flag] = warnings.get(flag, 0) + 1
            count += 1
        if count != len({r["pdf_page"] for r in manifest["pages"]}):
            raise ValueError("Duplicate page in manifest")
        if count != manifest["pages_completed"]:
            raise ValueError("Manifest completed count mismatch")
        if require_complete and count != len(document):
            raise ValueError("Bundle is incomplete")
    result = {
        "doc_id": config["doc_id"],
        "source_sha256": config["source_sha256"],
        "run_identity": key,
        "pages_expected": manifest["pages_expected"],
        "pages_verified": count,
        "complete": count == manifest["pages_expected"],
        "artifact_hashes_verified": True,
        "links_and_coordinates_verified": True,
        "warning_page_counts": warnings,
        "text_accuracy": "not evaluated by this audit",
        "human_review": "pending",
    }
    atomic_json(bundle / "audit.json", result)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = audit(args.source, args.bundle, args.require_complete)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"OCR audit: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
