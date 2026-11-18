"""Read pinned Git transcripts as PDF pages; no dependency on local OCR run folders."""

import hashlib
import json
from pathlib import Path

from src.domain.documents import PageText, ParsedDocument
from src.ingestion.errors import IngestionError
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.handoff import _blocks
from src.ingestion.validate import validate_source
from src.retrieval.filters import same_model

REPO = Path(__file__).resolve().parents[5]
REVIEW_LOCK = REPO / "reports/week-03/team-4.1/corpus-handoff-20261118/input-lock.json"
OCR_PAGE_MARKER = "reviewed_ocr_source"


class ReviewedOCRCatalog:
    def __init__(self, lock_path=REVIEW_LOCK, root=REPO):
        self.root = Path(root).resolve()
        self.lock_path = Path(lock_path)
        lock = json.loads(self.lock_path.read_text(encoding="utf-8"))
        if lock.get("schema_version") != 1 or not lock.get("documents"):
            raise IngestionError("Invalid reviewed OCR input lock")
        self.entries = {}
        self.ids = {}
        for entry in lock["documents"]:
            doc = entry["document"]
            digest = doc["checksum_sha256"]
            if digest in self.entries or doc["doc_id"] in self.ids:
                raise IngestionError("Duplicate reviewed OCR identity")
            self.entries[digest] = entry
            self.ids[doc["doc_id"]] = digest

    def _path(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise IngestionError("Reviewed OCR path escapes repository")
        return path

    def fingerprint(self):
        # The common chunk config changes for every reviewed corpus/parser revision.
        return hashlib.sha256(
            (sha256(self.lock_path) + sha256(Path(__file__))).encode()
        ).hexdigest()

    def entry_for(self, document):
        expected = self.ids.get(document.doc_id)
        if expected is not None and expected != document.checksum_sha256:
            raise IngestionError("Source changed: reviewed OCR requires a matching PDF checksum")
        entry = self.entries.get(document.checksum_sha256)
        if entry:
            source_model = entry["document"].get("model")
            if not document.model or not same_model(document.model, source_model):
                raise IngestionError("Reviewed OCR source belongs to a different vehicle")
            if document.doc_type != entry["document"]["doc_type"]:
                raise IngestionError("Reviewed OCR document type conflicts with registered source")
        return entry

    def parse(self, path, document):
        entry = self.entry_for(document)
        if entry is None:
            raise IngestionError("No reviewed OCR registered for this PDF")
        validate_source(path, document)
        log_path = self._path(entry["review_log"])
        expected_log = entry["pinned_files"].get(entry["review_log"])
        if not expected_log or sha256(log_path) != expected_log:
            raise IngestionError("Reviewed OCR log checksum mismatch")
        log = json.loads(log_path.read_text(encoding="utf-8"))
        records = log["pages"] if isinstance(log, dict) else log
        count = entry["page_count"]
        if sorted(row["pdf_page"] for row in records) != list(range(1, count + 1)):
            raise IngestionError("Incomplete reviewed OCR page log")
        pages = []
        for n in range(1, count + 1):
            transcript = log_path.parent / f"pdf-{n:03}.txt"
            if not transcript.is_file() or sha256(transcript) != entry["page_text_sha256"][str(n)]:
                raise IngestionError(f"Reviewed OCR transcript missing/changed: PDF {n}")
            warnings = [
                OCR_PAGE_MARKER,
                "OCR independent approval pending; not approved structured facts",
                "Vehicle year/trim/effective date are not verified by OCR",
                *entry.get("page_warnings", {}).get(str(n), []),
            ]
            printed = entry.get("printed_pages", {}).get(str(n))
            excluded = entry.get("excluded_pages", {}).get(str(n))
            if excluded:
                pages.append(PageText(page=n, text="", warnings=[*warnings, str(excluded)]))
                continue
            text = transcript.read_text(encoding="utf-8")
            context = f"{document.title} | PDF {n}"
            if printed is not None:
                context += f" | trang in {printed}"
            context += "\n[CẢNH BÁO NGUỒN: " + "; ".join(warnings[1:]) + "]"
            pages.append(
                PageText(
                    page=n,
                    page_label=str(printed) if printed is not None else None,
                    text=text,
                    blocks=_blocks(text, context),
                    warnings=warnings,
                )
            )
        return ParsedDocument(document=document, pages=pages)


class ReviewedPDFParser:
    """Registered source checksums use review text; other PDFs keep their native parser."""

    formats = ("pdf",)

    def __init__(self, native, catalog):
        self.native, self.catalog = native, catalog

    def parse(self, path, document):
        if self.catalog.entry_for(document) is not None:
            return self.catalog.parse(path, document)
        return self.native.parse(path, document)
