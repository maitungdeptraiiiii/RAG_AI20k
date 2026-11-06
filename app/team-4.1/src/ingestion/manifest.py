"""Load Document entries and resolve their local source artifact paths."""

from pathlib import Path

import yaml

from src.domain.documents import Document
from src.ingestion.errors import IngestionError
from src.ingestion.validate import SUPPORTED_SUFFIXES


def load_manifest(path: Path) -> list[Document]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"sources"}:
        raise IngestionError("Manifest must contain only a sources list")
    if not isinstance(payload["sources"], list):
        raise IngestionError("Manifest sources must be a list")
    documents = [Document.model_validate(item) for item in payload["sources"]]
    if len({d.doc_id for d in documents}) != len(documents):
        raise IngestionError("Duplicate doc_id in manifest")
    if len({d.checksum_sha256 for d in documents}) != len(documents):
        raise IngestionError("Duplicate checksum in manifest")
    return documents


def source_path(raw_dir: Path, document: Document) -> Path:
    suffixes = SUPPORTED_SUFFIXES.get(document.format)
    if suffixes is None:
        raise IngestionError("Week-1 manifest supports PDF and Markdown only")
    filename = f"{document.doc_id}{suffixes[0]}"
    if document.format == "pdf" and document.doc_type == "spec_sheet":
        return raw_dir / "brochures" / filename
    if document.format == "pdf" and document.doc_type == "manual":
        return raw_dir / "manuals" / filename
    if document.format == "markdown" and document.doc_type == "manual":
        return raw_dir.parent / "derived" / "manuals" / filename
    if document.format == "markdown" and document.doc_type == "warranty_policy":
        return raw_dir.parent / "derived" / "warranty-policies" / filename
    if document.format == "pdf" and document.doc_type == "sales_policy":
        if not document.version or not document.version.isdigit():
            raise IngestionError("sales_policy PDF requires a numeric year in version")
        return raw_dir / "sales-policies" / document.version / filename
    return raw_dir / filename
