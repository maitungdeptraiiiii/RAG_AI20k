"""Build a single isolated OCR+native corpus from available, checksum-verified car sources."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from scripts.scape.common.paths import source_path
from scripts.scape.inputs import load_source_entries
from src.core.privacy import mask_text
from src.domain.documents import Document, evidence_unit
from src.domain.sources import is_vinfast_url
from src.ingestion.export import _atomic_write
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.handoff import ReviewChunker
from src.ingestion.ocr.trial_store import load_bundle
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.om_html import OmHtmlParser
from src.ingestion.parsers.pdf_structured import StructuredPDFParser
from src.ingestion.pipeline import _mask_page
from src.ingestion.validate import validate_parsed


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def select_inputs(root, ocr):
    data = root / "data/team-4.1"
    manifests = sorted((data / "manifest").glob("*manual.yaml")) + [
        data / "manifest" / f
        for f in ("manuals.yaml", "warranty_books.yaml", "shared-policies.yaml")
    ]
    selected, decisions = [], []
    ids = {d.doc_id for d in ocr.documents}
    checksums = {d.checksum_sha256: d.doc_id for d in ocr.documents}
    for manifest in manifests:
        for entry in load_source_entries(manifest):
            path = source_path(data / "raw", entry)
            row = {
                "manifest": str(manifest.relative_to(root)),
                "doc_id": entry.doc_id,
                "path": str(path.relative_to(root)),
            }
            if entry.vehicle_group == "E-BUS" or (entry.model or "").upper().startswith("EB "):
                row["status"] = "excluded_non_car"
            elif not is_vinfast_url(entry.source_uri):
                row["status"] = "excluded_non_official"
            elif not path.is_file():
                row["status"] = "missing_file"
            elif sha256(path) != entry.checksum_sha256:
                row["status"] = "checksum_mismatch"
            elif entry.checksum_sha256 in checksums:
                row.update(status="duplicate", duplicate_of=checksums[entry.checksum_sha256])
            elif entry.doc_id in ids:
                raise ValueError("Conflicting checksum for one doc_id")
            else:
                doc = Document.model_validate(entry.model_dump(mode="json"))
                row["status"] = "selected"
                selected.append((path, doc, manifest))
                ids.add(doc.doc_id)
                checksums[doc.checksum_sha256] = doc.doc_id
            decisions.append(row)
    # No sales document is implicitly current just because the file is present.
    for name, reason in [
        ("sales_policies.yaml", "promotion_effective_dates_require_group2_verification"),
        ("vinfastvn.yaml", "dealer_profiles_prices_specs_require_group2_review"),
        ("brochures.yaml", "brochure_not_used_for_week3_specs"),
    ]:
        for entry in load_source_entries(data / "manifest" / name):
            decisions.append(
                {
                    "manifest": "data/team-4.1/manifest/" + name,
                    "doc_id": entry.doc_id,
                    "status": "held_out",
                    "reason": reason,
                }
            )
    return selected, decisions


def build(root, ocr_bundle, output):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    ocr = load_bundle(ocr_bundle)
    selected, decisions = select_inputs(root, ocr)
    identity = {
        "ocr_manifest_sha256": sha256(ocr_bundle / "manifest.json"),
        "native": [
            {
                "document": d.model_dump(mode="json"),
                "path": str(p.relative_to(root)),
                "manifest_sha256": sha256(m),
            }
            for p, d, m in selected
        ],
        "scope_decisions": decisions,
        "pdf_parser_margins_pt": [30, 34],
        "code_sha256": sha256(Path(__file__)),
        "helpers": {
            str(p.relative_to(root)): sha256(p)
            for p in [
                root / "app/team-4.1/src/ingestion/parsers/pdf_structured.py",
                root / "app/team-4.1/src/ingestion/parsers/om_html.py",
                root / "app/team-4.1/src/ingestion/parsers/markdown.py",
                root / "app/team-4.1/src/core/privacy.py",
                root / "app/team-4.1/src/ingestion/pdf_layout.py",
                root / "app/team-4.1/src/ingestion/normalize.py",
                root / "app/team-4.1/src/ingestion/chunkers/structured.py",
                root / "app/team-4.1/src/ingestion/pipeline.py",
            ]
        },
    }
    chunker = ReviewChunker(chunk_size=1200, chunk_overlap=0, review_identity=digest(identity))
    config_hash = chunker.config_hash()
    documents, chunks, provenance = [], [], []
    pages = [
        json.loads(line)
        for line in (ocr_bundle / "pages.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    for p in pages:
        p["text"] = mask_text(p["text"])
        p["source_unit"] = evidence_unit(p["doc_id"], page=p["pdf_page"])
        p["index_privacy_policy"] = "existing_mask_text"
    for doc in ocr.documents:
        documents.append(doc.model_dump(mode="json"))
    for old in ocr.chunks:
        chunk = old.model_copy(
            update={
                "chunk_id": f"{old.doc_id}#{config_hash}#{old.seq:05d}",
                "chunk_config_hash": config_hash,
                "text": mask_text(old.text),
            }
        )
        p = ocr.provenance[old.chunk_id] | {
            "chunk_id": chunk.chunk_id,
            "chunk_text_sha256": hashlib.sha256(chunk.text.encode()).hexdigest(),
            "index_privacy_policy": "existing_mask_text",
            "source_tier": "official",
            "doc_family": "manual",
        }
        chunks.append(chunk.model_dump(mode="json"))
        provenance.append(p)
    parsers = {
        "pdf": StructuredPDFParser(30, 34),
        "html": OmHtmlParser(),
        "markdown": MarkdownParser(),
    }
    for path, source_doc, _ in selected:
        # Catalog year/trim are retained as lineage; not asserted as verified vehicle applicability.
        doc = source_doc.model_copy(
            update={"model_year": None, "trim": None, "effective_date": None}
        )
        print(f"Parsing {doc.doc_id}", flush=True)
        parsed = parsers[doc.format].parse(path, doc)
        parsed = parsed.model_copy(
            update={"pages": [_mask_page(p, Counter()) for p in parsed.pages]}
        )
        warnings = validate_parsed(parsed)
        by_unit = {}
        for page in parsed.pages:
            unit = evidence_unit(
                doc.doc_id,
                page=page.page,
                section_id=page.section_id,
                section=page.section_path[0] if page.section_path else None,
            )
            record = {
                "doc_id": doc.doc_id,
                "pdf_page": page.page,
                "printed_page": page.page_label,
                "section_id": page.section_id,
                "section_path": page.section_path,
                "source_unit": unit,
                "source_uri": doc.source_uri,
                "source_pdf": str(path.relative_to(root)) if doc.format == "pdf" else None,
                "source_artifact": str(path.relative_to(root)),
                "source_sha256": doc.checksum_sha256,
                "review_status": "native_parser_not_visually_approved",
                "independent_approval": "pending",
                "facts_eligible": False,
                "model_year_status": "unverified",
                "catalog_model_year": source_doc.model_year,
                "warnings": sorted(set(warnings + page.warnings)),
                "excluded_reason": None,
                "evidence_kind": "native_extracted_text",
                "text": page.text,
                "source_tier": "official",
                "doc_family": doc.doc_type,
                "index_privacy_policy": "existing_mask_text",
            }
            if unit in by_unit:
                # Markdown subsections share their enclosing H1 evidence unit.
                # Keep all text under that citation; PDF page collisions are invalid.
                if page.page is not None:
                    raise ValueError(f"Duplicate PDF source unit: {unit}")
                previous = by_unit[unit]
                previous["text"] += "\n\n" + record["text"]
                previous["warnings"] = sorted(set(previous["warnings"] + record["warnings"]))
                previous["section_path"] = previous["section_path"][:1]
            else:
                by_unit[unit] = record
                pages.append(record)
        for chunk in chunker.chunk(parsed):
            unit = next(iter(chunk.evidence_units()))
            p = {k: v for k, v in by_unit[unit].items() if k != "text"} | {
                "chunk_id": chunk.chunk_id,
                "evidence_unit": unit,
                "chunk_text_sha256": hashlib.sha256(chunk.text.encode()).hexdigest(),
            }
            chunks.append(chunk.model_dump(mode="json"))
            provenance.append(p)
        documents.append(doc.model_dump(mode="json"))
    output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name, rows in [
        ("documents.jsonl", documents),
        ("chunks.jsonl", chunks),
        ("pages.jsonl", pages),
        ("provenance.jsonl", provenance),
    ]:
        _atomic_write(
            output / name, "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in rows)
        )
        hashes[name] = sha256(output / name)
    manifest = {
        "schema_version": 1,
        "purpose": "isolated_corpus_retrieval_trial",
        "production_ready": False,
        "num_documents": len(documents),
        "num_chunks": len(chunks),
        "num_pages": len(pages),
        "num_pdf_pages": sum(p["pdf_page"] is not None for p in pages),
        "num_section_units": sum(p["pdf_page"] is None for p in pages),
        "chunk_config_hash": config_hash,
        "chunking": chunker.configuration(),
        "artifacts_sha256": hashes,
        "input_identity": identity,
        "scope_counts": dict(Counter(d["status"] for d in decisions)),
        "source_anomalies_and_partial_reviews": "retained in per-page provenance",
        "ocr_review_statuses": ocr.manifest.get("source_set", []),
    }
    manifest["snapshot_id"] = "corpus-trial-" + digest(manifest)[:12]
    _atomic_write(
        output / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )
    load_bundle(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--ocr-bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.root.resolve(), args.ocr_bundle.resolve(), args.output.resolve())
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "input_identity"}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
