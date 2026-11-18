"""Prepare a unified, local-only ingestion handoff and a complete readiness report; no DB/LLM."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

import pymupdf
import yaml

from scripts.scape.common.catalog import write_source_manifest
from scripts.scape.common.paths import source_path
from scripts.scape.inputs import load_source_entries
from scripts.scape.vinfastvn import page_slug, parse_page, register_document, to_markdown
from src.core.config import get_settings, load_ingestion_config
from src.domain.documents import Document, PageText, ParsedDocument
from src.domain.sources import is_vinfast_url
from src.ingestion.export import _atomic_write
from src.ingestion.locations import locator_provenance_path, prepare_locations, write_jsonl
from src.ingestion.normalize import normalize_text
from src.ingestion.ocr.reviewed import ReviewedOCRCatalog
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.om_html import OmHtmlParser
from src.ingestion.validate import checksum_file, validate_parsed, validate_source
from src.tools.catalog import read_catalog, resolve_model

APP_DIR = Path(__file__).resolve().parents[1]
CATALOGS = {
    "brochures": "brochures.yaml",
    # Trước manuals: cùng PDF President; giữ doc_id eval dùng, mục manuals.yaml thành duplicate
    "president": "president-manual.yaml",
    "manuals": "manuals.yaml",
    "warranty": "warranty_books.yaml",
    "sales": "sales_policies.yaml",
    "sources": "sources.yaml",
    "vinfastvn": "vinfastvn.yaml",
}
SUPPLEMENTAL = {
    "samples": "sample.yaml",
    "legacy_vf3": "vf3-manual.yaml",
    "legacy_vf6": "vf6-manual.yaml",
}


def rebuild_profiles(root: Path, backup: Path) -> list[dict]:
    """Re-render saved HTML, preserving acquisition time and backing up changed derivatives."""
    outcomes = []
    for raw_path in sorted((root / "raw/vinfastvn").glob("*.html")):
        slug = raw_path.stem.removeprefix("vinfastvn-")
        destination = root / "processed/vinfastvn" / slug
        saved_path = destination / "sections.json"
        sidecar = raw_path.with_suffix(".meta.json")
        try:
            previous = json.loads(saved_path.read_text()) if saved_path.exists() else {}
            acquisition = json.loads(sidecar.read_text()) if sidecar.exists() else previous
            raw_hash = checksum_file(raw_path)
            if acquisition.get("checksum_sha256") != raw_hash or not acquisition.get(
                "retrieved_at"
            ):
                raise ValueError("Raw HTML has no matching acquisition provenance")
            uri = acquisition.get("source_uri", "")
            if page_slug(uri) != slug:
                raise ValueError("Raw filename and acquisition URL disagree")
            page = parse_page(uri, raw_path.read_bytes())
            page["retrieved_at"] = acquisition["retrieved_at"]
            previous_images = {row["source_uri"]: row for row in previous.get("images", [])}
            for image in page["images"]:
                old = previous_images.get(image["source_uri"], {})
                local = old.get("local_path")
                if local:
                    candidate = (root / "raw/vinfastvn" / local).resolve()
                    if (
                        candidate.is_relative_to((root / "raw/vinfastvn").resolve())
                        and candidate.is_file()
                        and checksum_file(candidate) == old.get("checksum_sha256")
                    ):
                        image.update(
                            {
                                key: old[key]
                                for key in (
                                    "local_path",
                                    "checksum_sha256",
                                    "bytes",
                                    "content_type",
                                )
                                if key in old
                            }
                        )
                        image["status"] = "present"
            markdown = to_markdown(page)
            destination.mkdir(parents=True, exist_ok=True)
            for path, content in (
                (saved_path, json.dumps(page, ensure_ascii=False, indent=2)),
                (destination / "sections.md", markdown),
            ):
                if path.exists() and path.read_text() != content:
                    archive = backup / path.relative_to(root)
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, archive)
                _atomic_write(path, content)
            # Source acquisition time is copied, never replaced by the preparation time.
            if not sidecar.exists():
                _atomic_write(
                    sidecar,
                    json.dumps(
                        {
                            "source_uri": uri,
                            "retrieved_at": page["retrieved_at"],
                            "checksum_sha256": raw_hash,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                )
            doc = register_document(root, page, markdown)
            outcomes.append(
                {
                    "doc_id": doc.doc_id,
                    "status": "prepared",
                    "raw_sha256": raw_hash,
                    "markdown_sha256": doc.checksum_sha256,
                    "images": len(page["images"]),
                    "images_saved": sum(im["status"] == "present" for im in page["images"]),
                    "colors": len(page["colors"]),
                    "tables": len(page["tables_html"]),
                }
            )
        except (OSError, ValueError, KeyError) as exc:
            outcomes.append({"slug": slug, "status": "error", "error": str(exc)})
    return outcomes


def inspect_document(
    entry, root: Path, group: str, parser_config, reviewed_ocr=None
) -> tuple[dict, Document | None]:
    path = source_path(root / "raw", entry)
    official = is_vinfast_url(entry.source_uri)
    exclusions = []
    if not official:
        exclusions.append("non_official_source")
    if group in SUPPLEMENTAL:
        exclusions.append("supplemental_catalog_not_default_corpus")
    if "emergency-response" in entry.doc_id:
        exclusions.append("rescue_audience_review_required")
    row = {
        "group": group,
        "doc_id": entry.doc_id,
        "source_uri": entry.source_uri,
        "path": str(path.relative_to(root)),
        "format": entry.format,
        "doc_type": entry.doc_type,
        "retrieved_at": entry.retrieved_at.isoformat() if entry.retrieved_at else None,
        "expected_checksum_sha256": entry.checksum_sha256,
        "source_official": official,
        "customer_corpus_exclusions": exclusions,
        "technical_ready": False,
        "customer_ingest_ready": False,
        "metadata_complete": bool(entry.checksum_sha256 and entry.retrieved_at),
        "file_exists": path.is_file(),
        "status": "pending_acquisition",
        "warnings": [],
        "ingest_chunker": parser_config.chunker,
    }
    if not row["metadata_complete"]:
        return row, None
    document = Document.model_validate(entry.model_dump(mode="json"))
    if document.doc_type == "vehicle_profile":
        details_path = path.with_suffix(".json")
        if details_path.is_file():
            details = json.loads(details_path.read_text())
            images = details.get("images", [])
            row["assets"] = {
                "references": len(images),
                "saved": sum(im.get("status") in {"present", "downloaded"} for im in images),
                "colors": len(details.get("colors", [])),
                "tables": len(details.get("tables_html", [])),
                "raw_sha256": details.get("checksum_sha256"),
            }
            if row["assets"]["saved"] < len(images):
                row["warnings"].append("image_files_pending")
        if document.model is None:
            row["warnings"].append("vehicle_profile_model_unresolved")
    if not path.is_file() or not path.stat().st_size:
        row["status"] = "missing_file"
        return row, document
    row["bytes"] = path.stat().st_size
    row["checksum_sha256"] = checksum_file(path)
    if row["checksum_sha256"] != document.checksum_sha256:
        row["status"] = "checksum_mismatch"
        return row, document
    try:
        validate_source(path, document)
        if (
            document.format == "pdf"
            and reviewed_ocr is not None
            and reviewed_ocr.entry_for(document) is not None
        ):
            parsed = reviewed_ocr.parse(path, document)
            row["parse_check"] = "pinned_reviewed_ocr"
            row["median_words_per_page"] = median(len(p.text.split()) for p in parsed.pages)
            row["ocr_independent_approval"] = "pending"
            row["warnings"].append("reviewed_OCR_not_approved_structured_facts")
        elif document.format == "pdf":
            # Availability probe only: do not run table detection or image/VLM extraction here.
            pages = []
            with pymupdf.open(path) as pdf:
                if pdf.needs_pass:
                    raise ValueError("Password-protected PDF requires review")
                for number, page in enumerate(pdf, 1):
                    text, warnings = normalize_text(page.get_text(), f"PDF page {number}")
                    pages.append(PageText(page=number, text=text, warnings=warnings))
            parsed = ParsedDocument(document=document, pages=pages)
            row["parse_check"] = "pdf_text_availability"
            word_counts = [len(page.text.split()) for page in pages]
            row["median_words_per_page"] = median(word_counts) if word_counts else 0
            row["pages_below_30_words"] = sum(count < 30 for count in word_counts)
        elif document.format == "markdown":
            parsed = MarkdownParser().parse(path, document)
            row["parse_check"] = "markdown_parser"
        elif document.format == "html":
            parsed = OmHtmlParser().parse(path, document)
            row["parse_check"] = "om_html_parser"
        else:
            row["status"] = "unsupported_document_format"
            return row, document
        row["warnings"].extend(validate_parsed(parsed))
        if row.get("parse_check") == "pinned_reviewed_ocr":
            row["warnings"] = list(dict.fromkeys(row["warnings"]))
        row["text_characters"] = sum(len(page.text.strip()) for page in parsed.pages)
        row["source_units"] = len(parsed.pages)
        row["empty_units"] = sum(not page.text.strip() for page in parsed.pages)
        if document.effective_date is None:
            row["warnings"].append("effective_date_unknown")
        if row["empty_units"]:
            row["warnings"].append("empty_units_require_visual_review")
        if row["empty_units"] > len(parsed.pages) / 2:
            row["status"] = "needs_ocr"
            row["error"] = "More than half of the source units have no extracted text"
            return row, document
        if document.format == "pdf" and row["median_words_per_page"] < 30:
            row.update(
                status="needs_ocr",
                error="Median extracted words per page below 30; " "OCR or visual review required",
            )
            return row, document
        row.update(status="ready", technical_ready=True, customer_ingest_ready=not exclusions)
    except (OSError, ValueError, RuntimeError) as exc:
        message = str(exc)
        row.update(
            status="needs_ocr" if "No usable text" in message else "parse_error", error=message
        )
    return row, document


def prepare(
    root: Path, output: Path, config_path: Path, *, rebuild: bool = True, reviewed_ocr: bool = False
) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    run_id = now.strftime("%Y%m%dT%H%M%S%f%z")
    profile_results = (
        rebuild_profiles(root, root / "processed/legacy/preparation" / run_id) if rebuild else []
    )
    parser_config = load_ingestion_config(config_path)
    ocr_catalog = ReviewedOCRCatalog() if reviewed_ocr else None
    rows, documents, review_candidates, catalog_errors = [], [], [], []
    catalog_path = root / "manifest/vehicles.yaml"
    vehicle_catalog = read_catalog(catalog_path)[0] if catalog_path.exists() else []
    survey_path = root / "manifest/manual_survey.yaml"
    survey = yaml.safe_load(survey_path.read_text()) if survey_path.exists() else {}
    manual_errors = {
        item.get("collection", {}).get("doc_id"): item["collection"]
        for item in survey.get("manuals", [])
        if item.get("collection", {}).get("status") in {"error", "incomplete"}
    }
    ids, checksums = {}, {}
    for group, name in (CATALOGS | SUPPLEMENTAL).items():
        manifest = root / "manifest" / name
        if not manifest.exists():
            catalog_errors.append({"group": group, "manifest": name, "error": "manifest_missing"})
            continue
        try:
            entries = load_source_entries(manifest)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            catalog_errors.append({"group": group, "manifest": name, "error": str(exc)})
            continue
        for entry in entries:
            row, document = inspect_document(entry, root, group, parser_config, ocr_catalog)
            row["manifest"] = "manifest/" + name
            if document and document.model:
                canonical = resolve_model(document.model, vehicle_catalog)
                row["source_model"] = document.model
                row["model"] = canonical or document.model
                if canonical:
                    vehicle_group = next(
                        v["group"] for v in vehicle_catalog if v["model"] == canonical
                    )
                    document = Document.model_validate(
                        document.model_dump(mode="json")
                        | {
                            "model": canonical,
                            "vehicle_group": vehicle_group,
                        }
                    )
                elif vehicle_catalog:
                    row["warnings"].append("model_not_in_vehicle_catalog")
            if group == "manuals" and entry.doc_id in manual_errors:
                collection = manual_errors[entry.doc_id]
                error = collection.get("error", "Incomplete collection")
                row["collection_error"] = error
                row["source_api_cache_dir"] = collection.get("cache_dir")
                if (
                    collection.get("error_code") == "artifact_checksum_mismatch"
                    or "content changed" in error
                ):
                    row.update(
                        status="artifact_checksum_mismatch",
                        customer_ingest_ready=False,
                        error=error,
                    )
                    row["customer_corpus_exclusions"].append("artifact_review_required")
                    for field in (
                        "candidate_path",
                        "candidate_checksum_sha256",
                        "candidate_bytes",
                    ):
                        row[field] = collection.get(field)
            if row["technical_ready"]:
                if document.doc_id in ids or document.checksum_sha256 in checksums:
                    row.update(
                        status="duplicate",
                        customer_ingest_ready=False,
                        duplicate_of=ids.get(document.doc_id)
                        or checksums[document.checksum_sha256],
                    )
                elif group not in SUPPLEMENTAL:
                    ids[document.doc_id] = document.doc_id
                    checksums[document.checksum_sha256] = document.doc_id
                if row["customer_ingest_ready"]:
                    documents.append(document.model_dump(mode="json"))
                else:
                    review_candidates.append(document.model_dump(mode="json"))
            rows.append(row)
            print(f"{group:12} {row['status']:18} {entry.doc_id}", flush=True)

    locations = []
    locator_files = sorted((root / "raw/vinfast_locators").glob("*.json"))
    locator_files += sorted((root / "raw/vinfast_locators").glob("*.json.gz"))
    for path in locator_files:
        if path.name.endswith(".meta.json"):
            continue
        row = {
            "group": "locators",
            "path": str(path.relative_to(root)),
            "status": "invalid",
            "technical_ready": False,
        }
        try:
            prepared = prepare_locations(path, locator_provenance_path(path))
            target = output / "locators" / path.name.removesuffix(".gz").removesuffix(".json")
            target.mkdir(parents=True, exist_ok=True)
            write_jsonl(
                target / "normalized.jsonl",
                (record.model_dump(mode="json") for record in prepared.records),
            )
            write_jsonl(target / "rejected.jsonl", prepared.rejected)
            official = is_vinfast_url(prepared.provenance.source)
            row.update(
                status="ready" if prepared.records and official else "review_required",
                technical_ready=bool(prepared.records),
                source_official=official,
                customer_ingest_ready=bool(prepared.records) and official,
                checksum_sha256=prepared.provenance.checksum_sha256,
                source_rows=prepared.source_rows,
                accepted=len(prepared.records),
                rejected=len(prepared.rejected),
                duplicate_rows=prepared.duplicate_rows,
                needs_review=sum(record.needs_review for record in prepared.records),
                quality_issues=dict(
                    Counter(issue for record in prepared.records for issue in record.quality_issues)
                ),
                prepared_dir=str(target.relative_to(root))
                if target.is_relative_to(root)
                else str(target),
                source_uri=prepared.provenance.source,
                retrieved_at=prepared.provenance.retrieved_at.isoformat(),
            )
        except (OSError, ValueError) as exc:
            row["error"] = str(exc)
        locations.append(row)
        print(f"locators     {row['status']:18} {path.name}", flush=True)
    if not locations:
        catalog_errors.append({"group": "locators", "error": "raw_snapshot_missing"})

    for row in rows:
        if row["group"] in {"legacy_vf3", "legacy_vf6"} and row["status"] == "missing_file":
            model = "VF 3" if row["group"] == "legacy_vf3" else "VF 6"
            replacement = next(
                (
                    r
                    for r in rows
                    if r["group"] == "manuals" and r.get("model") == model and r["technical_ready"]
                ),
                None,
            )
            if replacement:
                row.update(status="superseded", replacement_doc_id=replacement["doc_id"])

    workflow_steps = []
    if documents:
        workflow_steps.append(
            {
                "kind": "documents",
                "count": len(documents),
                "argv": [
                    sys.executable,
                    "-m",
                    "scripts.ingest",
                    "--manifest",
                    str(output / "documents.yaml"),
                    "--data-dir",
                    str(root),
                    "--config",
                    str(config_path),
                    *(["--reviewed-ocr"] if reviewed_ocr else []),
                ],
            }
        )
    eligible_locations = [row for row in locations if row.get("customer_ingest_ready")]
    if eligible_locations:
        latest = max(
            eligible_locations, key=lambda row: datetime.fromisoformat(row["retrieved_at"])
        )
        workflow_steps.append(
            {
                "kind": "locators",
                "accepted": latest["accepted"],
                "argv": [
                    sys.executable,
                    "-m",
                    "scripts.ingest_locations",
                    "--input",
                    str(root / latest["path"]),
                    "--out",
                    str(root / "processed/vinfast_locators/ingest"),
                ],
            }
        )
    write_source_manifest(
        output / "plan.yaml",
        {"prepared_at": now.isoformat(), "steps": workflow_steps, "auto_execute": False},
    )

    write_source_manifest(output / "documents.yaml", {"sources": documents})
    # Candidate manifests remain valid for the common reader, even for exact duplicates.
    unique_candidates, candidate_ids, candidate_hashes = [], set(), set()
    for doc in review_candidates:
        if doc["doc_id"] not in candidate_ids and doc["checksum_sha256"] not in candidate_hashes:
            unique_candidates.append(doc)
            candidate_ids.add(doc["doc_id"])
            candidate_hashes.add(doc["checksum_sha256"])
    write_source_manifest(output / "review_candidates.yaml", {"sources": unique_candidates})
    summary = []
    for group in CATALOGS | SUPPLEMENTAL:
        selected = [row for row in rows if row["group"] == group]
        summary.append(
            {
                "group": group,
                "catalog_entries": len(selected),
                "technical_ready": sum(row["technical_ready"] for row in selected),
                "files_present": sum(row["file_exists"] for row in selected),
                "metadata_complete": sum(row["metadata_complete"] for row in selected),
                "bytes_total": sum(row.get("bytes", 0) for row in selected),
                "customer_ingest_ready": sum(row["customer_ingest_ready"] for row in selected),
                "statuses": dict(Counter(row["status"] for row in selected)),
            }
        )
    report = {
        "schema_version": "1.0",
        "prepared_at": now.isoformat(),
        "data_dir": str(root),
        "config": str(config_path),
        "database_writes": 0,
        "llm_calls": 0,
        "customer_documents_ready": len(documents),
        "document_counts": {
            "catalog_entries": len(rows),
            "files_present": sum(row["file_exists"] for row in rows),
            "technical_ready": sum(row["technical_ready"] for row in rows),
            "customer_ingest_ready": len(documents),
            "review_candidates": len(unique_candidates),
            "statuses": dict(Counter(row["status"] for row in rows)),
            "model_names_normalized": sum(
                row.get("source_model") != row.get("model")
                for row in rows
                if row.get("source_model")
            ),
        },
        "summary": summary,
        "documents": rows,
        "locators": locations,
        "profile_rebuild": profile_results,
        "catalog_errors": catalog_errors,
        "limitations": [
            "Technical preflight does not approve business facts or publication.",
            "OCR, visual comparison, temporal conflict and PII review remain separate.",
            "PDF preflight probes text only; final table/figure parsing runs during ingestion.",
            "PDFs with fewer than 30 median words per page require OCR or visual review.",
            "Non-official, rescue-audience and supplemental documents are excluded "
            "from the default customer manifest.",
        ],
    }
    source_catalog = root / "manifest/catalog.yaml"
    if source_catalog.exists():
        handled = {
            "vinfast-product-cars",
            "vinfast-om-manuals",
            "vinfast-warranty-cars",
            "vinfast-warranty-motorcycles",
            "vinfast-warranty-buses",
            "vinfast-sales-policy",
            "vinfastvn-cars",
        }
        report["catalog_only_sources"] = [
            {
                "source_id": row.get("source_id"),
                "title": row.get("title"),
                "url": row.get("entry_url"),
                "status": "catalog_only_no_scraper",
            }
            for row in yaml.safe_load(source_catalog.read_text()).get("sources", [])
            if row.get("source_id") not in handled
        ]
    report["workflow_steps"] = workflow_steps
    _atomic_write(output / "report.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_jsonl(output / "provenance.jsonl", rows)
    lines = [
        "# Báo cáo chuẩn bị ingest — Team 4.1",
        "",
        f"Thời điểm: {now.isoformat()}",
        "",
        "Kiểm checksum và parse local; không ghi DB, không gọi LLM. "
        "Sẵn sàng kỹ thuật chưa phải phê duyệt nội dung hoặc phát hành snapshot.",
        "",
        "| Luồng | Mục catalog | Qua kiểm kỹ thuật | Có trong manifest khách hàng | Trạng thái |",
        "|---|---:|---:|---:|---|",
    ]
    for row in summary:
        lines.append(
            f"| {row['group']} | {row['catalog_entries']} | {row['technical_ready']} "
            f"| {row['customer_ingest_ready']} | {row['statuses']} |"
        )
    lines += ["", "## Locator", ""]
    for row in locations:
        lines.append(
            f"- `{row['path']}`: {row['status']}; nguồn {row.get('source_rows', 0):,}, "
            f"chấp nhận {row.get('accepted', 0):,}, loại {row.get('rejected', 0):,}, "
            f"cần review {row.get('needs_review', 0):,}."
        )
    lines += [
        "",
        "## Các mục chưa bàn giao vào manifest khách hàng",
        "",
        "| Luồng | doc_id | Trạng thái | Lý do |",
        "|---|---|---|---|",
    ]
    for row in rows:
        if not row["customer_ingest_ready"]:
            reason = (
                row.get("error") or ", ".join(row["customer_corpus_exclusions"]) or row["status"]
            )
            lines.append(
                f"| {row['group']} | {row['doc_id']} | {row['status']} "
                f"| {reason.replace('|', '/')} |"
            )
    for error in catalog_errors:
        lines.append(f"\nLỗi catalog: `{error['group']}` — {error['error']}")
    lines += ["", "## Nguồn mới chỉ có catalog, chưa có scraper", ""]
    for row in report.get("catalog_only_sources", []):
        lines.append(f"- {row['title']}: {row['url']}")
    lines += [
        "",
        "## Bàn giao",
        "",
        "- `documents.yaml`: tài liệu qua kiểm kỹ thuật, thuộc phạm vi nguồn khách hàng.",
        "- `review_candidates.yaml`: tài liệu parse được nhưng bị giữ để duyệt/phạm vi khác.",
        "- `provenance.jsonl`, `report.json`: nguồn, checksum, đường dẫn, trạng thái và cảnh báo.",
        "- `locators/*/normalized.jsonl`: dữ liệu chuẩn hóa; "
        "ingest locator vẫn dùng raw JSON + sidecar theo CLI riêng.",
        "- Metadata nguồn và ngày thu thập được giữ nguyên; ngày hiệu lực chưa rõ vẫn để null.",
        "- Không có bước tự nhập prices/specs/warranty facts hoặc tự activate snapshot.",
        "- `plan.yaml`: argv cho bước tiếp theo; chọn locator mới nhất, chưa tự chạy.",
    ]
    lines += [
        "",
        "## Tổng số và kiểm tra kỹ thuật",
        "",
        f"- Tổng: {len(rows)} mục tài liệu; có file {report['document_counts']['files_present']}; "
        f"qua kỹ thuật {report['document_counts']['technical_ready']}; "
        f"bàn giao khách hàng {len(documents)}; ứng viên review {len(unique_candidates)}.",
        "- PDF kiểm tra lớp text; trung vị dưới 30 từ/trang cần OCR hoặc kiểm tra ảnh.",
        "- Cảnh báo và metadata gốc/canonical từng tài liệu được ghi trong report.json.",
        "",
        "## Chi tiết toàn bộ tài liệu",
        "",
        "| Luồng | doc_id | File | Trạng thái | Nguồn |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['group']} | {row['doc_id']} | {row['path']} "
            f"| {row['status']} | {row['source_uri']} |"
        )
    _atomic_write(output / "REPORT.md", "\n".join(lines) + "\n")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reviewed-ocr",
        action="store_true",
        help="Use pinned Git transcripts for registered OCR PDFs (also REVIEWED_OCR=1)",
    )
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument(
        "--no-rebuild-profiles",
        action="store_true",
        help="Chỉ kiểm kê manifest/file đã có, không dựng lại Markdown xe",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    root = args.data_dir or settings.data_dir
    root = (root if root.is_absolute() else APP_DIR / root).resolve()
    config = args.config or settings.config_path
    config = config if config.is_absolute() else APP_DIR / config
    output = args.out or root / "processed/ingest_ready"
    output = output if output.is_absolute() else APP_DIR / output
    report = prepare(
        root,
        output,
        config,
        rebuild=not args.no_rebuild_profiles,
        reviewed_ocr=args.reviewed_ocr or settings.reviewed_ocr,
    )
    print(f"Customer document inputs: {report['customer_documents_ready']}")
    print(f"Report: {output / 'REPORT.md'}")
    return int(
        bool(report["catalog_errors"])
        or any(
            not row["technical_ready"] for row in report["documents"] if row["group"] in CATALOGS
        )
        or any(not row["technical_ready"] for row in report["locators"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
