"""Resolve original sources in raw/ and transformed ingestion inputs in processed/."""

from pathlib import Path

from scripts.scape.common.catalog import SourceEntry
from src.domain.documents import Document
from src.ingestion.validate import SUPPORTED_SUFFIXES, UNSUPPORTED_FORMAT


def source_path(raw_dir: Path, document: Document | SourceEntry) -> Path:
    return artifact_path(
        raw_dir, document.doc_id, document.format, document.doc_type, document.version
    )


def artifact_path(
    raw_dir: Path, doc_id: str, file_format: str, doc_type: str, version: str | None = None
) -> Path:
    """Resolve collector paths and local inputs using the same artifact layout."""
    suffixes = SUPPORTED_SUFFIXES.get(file_format)
    if suffixes is None:
        raise ValueError(UNSUPPORTED_FORMAT)
    filename = f"{doc_id}{suffixes[0]}"
    if file_format == "markdown" and doc_type == "vehicle_profile":
        return (
            raw_dir.parent
            / "processed/vinfastvn"
            / doc_id.removeprefix("vinfastvn-")
            / "sections.md"
        )
    if file_format == "pdf" and doc_type == "spec_sheet":
        return raw_dir / "brochures" / filename
    if file_format == "pdf" and doc_type == "manual":
        return raw_dir / "manuals" / "pdf" / filename
    if file_format in {"markdown", "html"} and doc_type == "manual":
        kind = "markdown" if file_format == "markdown" else "html"
        return raw_dir.parent / "processed" / "manuals" / kind / filename
    if file_format == "pdf" and doc_type == "warranty_policy":
        return raw_dir / "warranty" / filename
    if file_format == "markdown" and doc_type == "warranty_policy":
        return raw_dir.parent / "processed" / "warranty" / "markdown" / filename
    if file_format == "pdf" and doc_type == "sales_policy":
        return raw_dir / "sale-policies" / filename
    return raw_dir / filename
