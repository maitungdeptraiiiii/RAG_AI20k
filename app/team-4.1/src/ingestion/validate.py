"""Validate source bytes and parsed content before writing to storage."""

import hashlib
import unicodedata
from pathlib import Path

from src.domain.documents import Document, ParsedDocument, SourceFormat, evidence_unit
from src.ingestion.errors import IngestionError, UnsupportedFormatError

SUPPORTED_SUFFIXES = {SourceFormat.PDF: (".pdf",), SourceFormat.MARKDOWN: (".md", ".markdown")}


def checksum_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_source(path: Path, document: Document) -> None:
    if document.format not in SUPPORTED_SUFFIXES:
        raise UnsupportedFormatError("Week 1 supports PDF and Markdown only")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES[document.format]:
        raise UnsupportedFormatError("File extension does not match document format")
    if not path.is_file() or path.stat().st_size == 0:
        raise IngestionError(f"Source is missing or empty: {path.name}")
    if not document.title.strip() or not document.source_uri.strip():
        raise IngestionError("Document title and source_uri must not be blank")
    if document.retrieved_at.utcoffset() is None:
        raise IngestionError("retrieved_at must include a timezone")
    if checksum_file(path) != document.checksum_sha256:
        raise IngestionError(f"Checksum mismatch for {document.doc_id}")


def validate_parsed(parsed: ParsedDocument) -> list[str]:
    warnings: list[str] = []
    seen_sections: set[str] = set()
    has_text = False
    for index, page in enumerate(parsed.pages, start=1):
        if not unicodedata.is_normalized("NFC", page.text):
            raise IngestionError("Parser output must use Unicode NFC")
        if parsed.document.format == SourceFormat.PDF:
            if page.page != index:
                raise IngestionError("PDF pages must retain physical 1-based numbering")
        else:
            if page.page is not None or not page.section_path or not page.section_path[0].strip():
                raise IngestionError("Markdown requires a section path and page=None")
            unit = evidence_unit(parsed.document.doc_id, section=page.section_path[0])
            if unit in seen_sections:
                raise IngestionError("Markdown headings have duplicate evidence units")
            seen_sections.add(unit)
        if page.text.strip():
            has_text = True
        else:
            warnings.append(f"Empty source unit {index}; no chunks will be generated for it")
    if not has_text:
        raise IngestionError("No usable text; scanned PDF needs OCR (outside week-1 scope)")
    return warnings
