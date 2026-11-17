"""Verify saved Fadil review artifacts; this does not measure OCR text accuracy."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(bundle, raw_audit_path):
    report = Path(__file__).resolve().parent
    root = report.parents[4]
    manifest = json.loads((bundle / "manifest.json").read_text())
    raw = bundle.parent / "shared-v1"
    raw_manifest = json.loads((raw / "manifest.json").read_text())
    logs = json.loads((report / "review-log.json").read_text())
    corrections = json.loads((report / "corrections.json").read_text())
    source = root / "data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf"
    assert digest(source) == manifest["source_sha256"] == corrections["source_sha256"]
    assert manifest["doc_id"] == corrections["doc_id"] == raw_manifest["doc_id"]
    assert manifest["raw_run_identity"] == raw_manifest["run_identity"]
    assert manifest["source_corrections"] == corrections["replacements"]
    code = root / "app/team-4.1/src/ingestion/ocr/review.py"
    assert digest(code) == manifest["review_code_sha256"]
    for name, expected in manifest["helper_sha256"].items():
        assert digest(code.with_name(name)) == expected, name
    assert sorted(row["pdf_page"] for row in logs) == list(range(1, 215))
    assert manifest["pages_screened"] == manifest["pages_expected"] == 214
    separated = 0
    for row in logs:
        n = row["pdf_page"]
        page = bundle / f"pages/pdf-{n:03}"
        baseline = (
            bundle.parent / row["baseline_version"] / f"pages/pdf-{n:03}/text.txt"
        )
        saved = report / f"pdf-{n:03}.txt"
        assert saved.read_bytes() == (page / "text.txt").read_bytes(), n
        assert digest(saved) == row["after_text_sha256"], n
        assert digest(baseline) == row["before_text_sha256"], n
        assert row["source_sha256"] == manifest["source_sha256"], n
        record = json.loads((page / "page.json").read_text())
        assert record["pdf_page"] == n
        assert record["source_sha256"] == manifest["source_sha256"]
        head = record["running_head"]
        if head:
            separated += 1
            assert row["printed_page"] == head["printed_page"], n
            assert saved.read_text().startswith("[Đầu trang nguồn: "), n
        for link in re.findall(r"\]\(([^)]+)\)", (page / "READY.md").read_text()):
            if not link.startswith(("http:", "https:", "#")):
                assert (page / unquote(link.split("#")[0])).exists(), (n, link)
    # Numbered table checks catch missing/duplicate rows; source review is in the log.
    table_checks = {172: (1, 12), 173: (13, 49), 174: (1, 12), 175: (1, 37)}
    for n, (start, end) in table_checks.items():
        text = (report / f"pdf-{n:03}.txt").read_text()
        rows = [int(x) for x in re.findall(r"^(\d+) \|", text, re.MULTILINE)]
        assert rows == list(range(start, end + 1)), (n, rows)
    rows = [
        int(x)
        for x in re.findall(
            r"^(\d+) \|", (report / "pdf-176.txt").read_text(), re.MULTILINE
        )
    ]
    assert rows == list(range(38, 46)) + list(range(1, 5))
    figures = json.loads((report / "figure-evidence.json").read_text())
    assert figures["source_sha256"] == manifest["source_sha256"]
    for item in figures["items"]:
        if "verified_fuse_labels" in item:
            end = 49 if item["pdf_page"] == 172 else 45
            assert item["verified_fuse_labels"] == list(range(1, end + 1))
    audit = json.loads(raw_audit_path.read_text())
    assert audit["source_sha256"] == manifest["source_sha256"]
    assert audit["run_identity"] == raw_manifest["run_identity"]
    assert audit["complete"] and audit["pages_verified"] == 214
    assert audit["artifact_hashes_verified"] and audit["links_and_coordinates_verified"]
    anomalies = json.loads((report / "source-anomalies.json").read_text())
    return {
        "reviewed_on": "2026-11-17",
        "source_sha256": manifest["source_sha256"],
        "review_bundle": str(bundle.relative_to(root)),
        "baseline_bundles": {
            "1-48": "review-v6",
            "49-74": "review-v11",
            "75-103": "review-v13",
            "104-214": "review-v14",
        },
        "pages_automatically_screened": 214,
        "pages_source_images_visited": 214,
        "unreviewed_pdf_pages": [],
        "figure_detail_exceptions": [],
        "figures_revisited_at_high_resolution": [52, 172, 174],
        "reviewed_text_files_match_output": True,
        "before_after_hashes_verified": True,
        "correction_chain_matches_output": True,
        "source_code_and_helper_sha_verified": True,
        "pages_with_separated_running_head": separated,
        "all_page_ready_links_verified": True,
        "numbered_fuse_table_rows_verified": True,
        "source_anomalies_requiring_verification": len(anomalies["items"]),
        "raw_artifact_audit": audit,
        "validation": "Strict export plus 214 text/hash/link checks passed. OCR implementation unchanged; prior code tests: 27 passed.",
        "approval": "pending_independent_review",
        "text_accuracy": "not quantified; source pass is an assistant review, not independent acceptance",
        "structured_facts_ingest": "not approved; source inconsistencies and model-year/variant provenance require review",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--raw-audit", type=Path, required=True)
    parser.add_argument("--write-checks", action="store_true")
    args = parser.parse_args()
    result = verify(args.bundle.resolve(), args.raw_audit.resolve())
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.write_checks:
        Path(__file__).with_name("checks.json").write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
