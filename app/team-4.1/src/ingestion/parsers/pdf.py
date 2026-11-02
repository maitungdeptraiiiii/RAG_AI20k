"""Text PDF parser preserving physical page numbers, including blank pages."""

import unicodedata
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.domain.documents import Document, PageText, ParsedDocument
from src.ingestion.errors import IngestionError


class PDFParser:
    formats = ("pdf",)

    def parse(self, path: Path, document: Document) -> ParsedDocument:
        try:
            with path.open("rb") as stream:
                reader = PdfReader(stream)
                if reader.is_encrypted and not reader.decrypt(""):
                    raise IngestionError("Password-protected PDFs are not supported")
                labels = reader.page_labels
                pages = [
                    PageText(
                        page=number,
                        page_label=labels[number - 1],
                        text=unicodedata.normalize("NFC", page.extract_text() or ""),
                    )
                    for number, page in enumerate(reader.pages, start=1)
                ]
        except (PdfReadError, OSError, KeyError) as exc:
            raise IngestionError(f"Cannot parse PDF: {path.name}") from exc
        if not pages:
            raise IngestionError("PDF has no pages")
        return ParsedDocument(document=document, pages=pages)
