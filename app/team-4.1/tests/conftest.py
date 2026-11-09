"""Synthetic input files only; these are not VinFast policy or evaluation data."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from src.domain.documents import Document
from src.ingestion.validate import checksum_file


@pytest.fixture
def make_document():
    def make(path: Path, **overrides) -> Document:
        return Document.model_validate(
            {
                "doc_id": "fx-manual-vi",
                "title": "Tài liệu thử nghiệm",
                "source_uri": f"upload://{path.name}",
                "format": "pdf" if path.suffix == ".pdf" else "markdown",
                "doc_type": "manual",
                "model": "VF 8",
                "model_year": 2024,
                "checksum_sha256": checksum_file(path),
                "retrieved_at": datetime(2026, 11, 2, tzinfo=UTC),
                **overrides,
            }
        )

    return make


@pytest.fixture
def markdown_file(tmp_path):
    path = tmp_path / "manual.md"
    path.write_text(
        "# An toàn\nNội dung giả lập về áp suất lốp.\n\n"
        "## Kiểm tra\nĐây chỉ là dữ liệu kiểm thử.\n\n"
        "# Bảo dưỡng\nNội dung giả lập về bảo dưỡng.\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def pdf_file(tmp_path):
    path = tmp_path / "manual.pdf"
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_reference = writer._add_object(font)
    for content in ("Synthetic manual page one", "", "Synthetic page three"):
        page = writer.add_blank_page(width=612, height=792)
        if content:
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_reference}),
                }
            )
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 50 700 Td ({content}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    writer.set_page_label(0, 2, style="/r")
    writer.write(path)
    return path
