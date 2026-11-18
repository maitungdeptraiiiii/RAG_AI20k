"""Pinned OCR transcripts to an isolated retrieval trial; no DB, network or model calls."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from src.domain.documents import Document, PageText, ParsedDocument, TextBlock
from src.ingestion.chunkers.structured import StructuredChunker
from src.ingestion.export import _atomic_write
from src.ingestion.ocr.contract import sha256


def _path(root: Path, value: str) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Input path escapes repository: {value}")
    return path


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@dataclass(frozen=True)
class ReviewChunker(StructuredChunker):
    review_identity: str = ""
    name = "ocr_review_structured"

    def configuration(self):
        return super().configuration() | {
            "processing_version": "ocr-handoff-nfc-page-table-context-v3",
            "handoff_code_sha256": sha256(Path(__file__)),
            "review_identity": self.review_identity,
        }


def _blocks(text: str, context: str) -> list[TextBlock]:
    """Keep row boundaries, repeating the actual table column header on each piece."""
    result = []
    for paragraph in re.split(r"\n\s*\n", text):
        lines = paragraph.splitlines()
        header = context
        rows = []
        for line in lines:
            # Unit labels like [mm] are source text, not editorial brackets to remove.
            columns = [part.strip().casefold() for part in re.split(r"[|\t]", line) if part.strip()]
            is_header = any(
                part in {"số", "mạch", "đơn vị", "kích thước lốp", "hạng mục bảo dưỡng"}
                for part in columns
            )
            if ("|" in line or "\t" in line) and is_header:
                prefix = []
                if rows:
                    if len(rows) <= 4 and all(len(row) < 120 and "|" not in row for row in rows):
                        prefix = rows
                    else:
                        result.append(TextBlock(header=header, rows=rows))
                    rows = []
                header = "\n".join([context, *prefix, line])
            else:
                rows.append(line)
        if rows:
            result.append(TextBlock(header=header, rows=rows))
    return result


def prepare(root: Path, lock_path: Path, output: Path, *, chunk_size: int = 1200) -> dict:
    lock = _json(lock_path)
    if lock.get("schema_version") != 1 or not lock.get("documents"):
        raise ValueError("Expected a nonempty OCR handoff lock v1")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    documents, chunks, pages, provenance = [], [], [], []
    chunker = ReviewChunker(chunk_size=chunk_size, chunk_overlap=0, review_identity=_digest(lock))
    seen = set()
    # Validate ALL inputs before creating output, including partial-review Lux A.
    for entry in lock["documents"]:
        doc = Document.model_validate(entry["document"])
        if doc.doc_id in seen:
            raise ValueError("Duplicate document identity")
        seen.add(doc.doc_id)
        if doc.model_year is not None or doc.effective_date is not None or doc.trim is not None:
            raise ValueError("Unverified model year, trim and effective date must remain null")
        source = _path(root, entry["source_pdf"])
        if sha256(source) != doc.checksum_sha256:
            raise ValueError(f"PDF checksum mismatch: {doc.doc_id}")
        bundle = _path(root, entry["bundle"])
        if output.resolve().is_relative_to(bundle) or bundle.is_relative_to(output.resolve()):
            raise ValueError("Output must be separate from source bundle")
        for relative, digest in entry["pinned_files"].items():
            target = _path(root, relative)
            if sha256(target) != digest:
                raise ValueError(f"Pinned artifact changed: {relative}")
        manifest = _json(bundle / "manifest.json")
        if manifest["source_sha256"] != doc.checksum_sha256:
            raise ValueError("Review/source identity mismatch")
        count = entry["page_count"]
        if manifest["pages_expected"] != count:
            raise ValueError("Page count mismatch")
        actual = {p.name for p in (bundle / "pages").glob("pdf-*") if p.is_dir()}
        if actual != {f"pdf-{n:03}" for n in range(1, count + 1)}:
            raise ValueError("Missing or unexpected physical PDF pages")
        if any(not 1 <= int(n) <= count for n in entry["excluded_pages"]):
            raise ValueError("Excluded page outside source")
        if len(entry["page_text_sha256"]) != count:
            raise ValueError("Incomplete text checksum lock")
        if entry.get("review_log"):
            log = _json(_path(root, entry["review_log"]))
            records = log if isinstance(log, list) else log["pages"]
            if sorted(r["pdf_page"] for r in records) != list(range(1, count + 1)):
                raise ValueError("Incomplete review log")
            for row in records:
                expected = row.get("after_text_sha256", row.get("reviewed_text_sha256"))
                if expected != entry["page_text_sha256"][str(row["pdf_page"])]:
                    raise ValueError("Reviewed transcript changed since source review")
        parsed_pages, by_page = [], {}
        for n in range(1, count + 1):
            folder = bundle / f"pages/pdf-{n:03}"
            text_file = folder / "text.txt"
            if sha256(text_file) != entry["page_text_sha256"][str(n)]:
                raise ValueError(f"Page transcript changed: {doc.doc_id}@p{n}")
            if sha256(folder / "page.json") != entry["page_metadata_sha256"][str(n)]:
                raise ValueError("Page geometry/review metadata changed")
            record = _json(folder / "page.json")
            if record["pdf_page"] != n or record["source_sha256"] != doc.checksum_sha256:
                raise ValueError("Page/source mismatch")
            # Lux A physical pages are spreads; never synthesize a single printed folio.
            printed = entry.get("printed_pages", {}).get(str(n))
            text = unicodedata.normalize("NFC", text_file.read_text()).replace("\x00", "")
            text = re.sub(r"^\[Đầu trang nguồn: [^\n]+\]\s*\n", "", text).strip()
            warnings = entry.get("page_warnings", {}).get(str(n), [])
            exclusion = entry["excluded_pages"].get(str(n))
            page_info = {
                "doc_id": doc.doc_id,
                "pdf_page": n,
                "printed_page": printed,
                "source_uri": doc.source_uri,
                "source_pdf": entry["source_pdf"],
                "source_sha256": doc.checksum_sha256,
                "review_bundle": entry["bundle"],
                "review_text_sha256": entry["page_text_sha256"][str(n)],
                "review_status": entry["review_status"],
                "independent_approval": "pending",
                "model_year_status": "unverified",
                "catalog_model_year": entry.get("catalog_model_year"),
                "facts_eligible": False,
                "warnings": warnings,
                "excluded_reason": exclusion,
                "evidence_kind": "review_transcript_with_editorial"
                if re.search(
                    r"\[(?:biểu tượng|ô\b|ghi chú|hình|ảnh|mô tả|các cột|không ghi)", text, re.I
                )
                else "review_transcript",
                "text": text,
            }
            pages.append(page_info)
            by_page[n] = page_info
            if not text or exclusion:
                continue
            context = f"{doc.title} | PDF {n}"
            if printed is not None:
                context += f" | trang in {printed}"
            if warnings:
                context += "\n[CẢNH BÁO NGUỒN: " + "; ".join(warnings) + "]"
            parsed_pages.append(
                PageText(
                    page=n,
                    page_label=str(printed) if printed is not None else None,
                    text=text,
                    blocks=_blocks(text, context),
                )
            )
        if not parsed_pages:
            raise ValueError("Document has no retrievable trial pages")
        doc_chunks = chunker.chunk(ParsedDocument(document=doc, pages=parsed_pages))
        for chunk in doc_chunks:
            p = by_page[chunk.page_start]
            provenance.append(
                {k: v for k, v in p.items() if k != "text"}
                | {
                    "chunk_id": chunk.chunk_id,
                    "chunk_text_sha256": hashlib.sha256(chunk.text.encode("utf-8")).hexdigest(),
                    "evidence_unit": f"{doc.doc_id}@p{chunk.page_start}",
                }
            )
        documents.append(doc.model_dump(mode="json"))
        chunks.extend(c.model_dump(mode="json") for c in doc_chunks)
    output.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    for name, values in (
        ("documents.jsonl", documents),
        ("pages.jsonl", pages),
        ("chunks.jsonl", chunks),
        ("provenance.jsonl", provenance),
    ):
        _atomic_write(
            output / name, "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in values)
        )
        artifacts[name] = sha256(output / name)
    summary = {
        "schema_version": 1,
        "purpose": "isolated_ocr_retrieval_trial",
        "production_ready": False,
        "input_lock_sha256": sha256(lock_path),
        "chunking": chunker.configuration(),
        "chunk_config_hash": chunker.config_hash(),
        "num_documents": len(documents),
        "num_pages": len(pages),
        "num_chunks": len(chunks),
        "excluded_pages": [
            {"doc_id": p["doc_id"], "pdf_page": p["pdf_page"], "reason": p["excluded_reason"]}
            for p in pages
            if p["excluded_reason"]
        ],
        "source_set": [
            {
                "doc_id": e["document"]["doc_id"],
                "review_status": e["review_status"],
                "bundle": e["bundle"],
            }
            for e in lock["documents"]
        ],
        "artifacts_sha256": artifacts,
    }
    summary["snapshot_id"] = "ocr-trial-" + _digest(summary)[:12]
    _atomic_write(
        output / "manifest.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    return summary
