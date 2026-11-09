"""Manifest entries have exactly the Document schema; raw filenames are derived from IDs."""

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
    return raw_dir / f"{document.doc_id}{suffixes[0]}"
