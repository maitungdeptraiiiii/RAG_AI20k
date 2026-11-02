import unicodedata

import pytest
from pypdf import PdfWriter

from src.domain.documents import PageText, ParsedDocument
from src.domain.ports import Chunker, Parser
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.errors import IngestionError, UnsupportedFormatError
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.pdf import PDFParser
from src.ingestion.validate import validate_parsed, validate_source


def test_pdf_physical_pages_labels_and_blank_page(pdf_file, make_document):
    parser = PDFParser()
    assert isinstance(parser, Parser)
    parsed = parser.parse(pdf_file, make_document(pdf_file))
    assert [page.page for page in parsed.pages] == [1, 2, 3]
    assert [page.page_label for page in parsed.pages] == ["i", "ii", "iii"]
    assert "page one" in parsed.pages[0].text
    assert not parsed.pages[1].text.strip()
    assert len(validate_parsed(parsed)) == 1
    chunks = FixedSizeChunker().chunk(parsed)
    assert [chunk.page_start for chunk in chunks] == [1, 3]
    assert chunks[1].evidence_units() == {"fx-manual-vi@p3"}


def test_scanned_pdf_reports_ocr(tmp_path, make_document):
    path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(path)
    with pytest.raises(IngestionError, match="OCR"):
        validate_parsed(PDFParser().parse(path, make_document(path)))


def test_invalid_pdf(tmp_path, make_document):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not a PDF")
    with pytest.raises(IngestionError, match="Cannot parse PDF"):
        PDFParser().parse(path, make_document(path))


def test_encrypted_pdf(tmp_path, make_document):
    path = tmp_path / "secret.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("password")
    writer.write(path)
    with pytest.raises(IngestionError, match="Password-protected"):
        PDFParser().parse(path, make_document(path))


def test_markdown_h1_and_nested_headings(markdown_file, make_document):
    parser = MarkdownParser()
    assert isinstance(parser, Parser)
    parsed = parser.parse(markdown_file, make_document(markdown_file))
    assert [page.section_path for page in parsed.pages] == [["An toàn"], ["Bảo dưỡng"]]
    assert all(page.page is None for page in parsed.pages)
    assert "## Kiểm tra" in parsed.pages[0].text
    assert validate_parsed(parsed) == []


def test_markdown_fences_setext_and_unicode(tmp_path, make_document):
    path = tmp_path / "unicode.md"
    source = "Mở đầu\n\nTiêu đề\n====\nÁp suất\n```md\n# code\n```\n# Sau\nKết thúc"
    path.write_text(unicodedata.normalize("NFD", source), encoding="utf-8")
    parsed = MarkdownParser().parse(path, make_document(path))
    assert [p.section_path[0] for p in parsed.pages] == [
        "Tài liệu thử nghiệm",
        "Tiêu đề",
        "Sau",
    ]
    assert "# code" in parsed.pages[1].text
    assert all(unicodedata.is_normalized("NFC", p.text) for p in parsed.pages)


def test_markdown_without_heading_uses_title(tmp_path, make_document):
    path = tmp_path / "plain.md"
    path.write_text("Nội dung không có heading", encoding="utf-8")
    parsed = MarkdownParser().parse(path, make_document(path))
    assert parsed.pages[0].section_path == ["Tài liệu thử nghiệm"]


@pytest.mark.parametrize("content", ["#\ntext", "# Một\na\n# Một\nb", "# A B\na\n# A-B\nb"])
def test_ambiguous_markdown_headings_rejected(tmp_path, make_document, content):
    path = tmp_path / "ambiguous.md"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(IngestionError):
        validate_parsed(MarkdownParser().parse(path, make_document(path)))


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (10, -1), (10, 11), (True, 0)])
def test_bad_chunk_config(size, overlap):
    with pytest.raises(ValueError):
        FixedSizeChunker(size, overlap)


def test_chunk_overlap_coverage_metadata_and_ids(markdown_file, make_document):
    document = make_document(markdown_file)
    parsed = ParsedDocument(
        document=document,
        pages=[
            PageText(section_path=["Test"], text="0123456789abcdefghij"),
        ],
    )
    chunker = FixedSizeChunker(chunk_size=10, chunk_overlap=3)
    assert isinstance(chunker, Chunker)
    chunks = chunker.chunk(parsed)
    assert [c.text for c in chunks] == ["0123456789", "789abcdefg", "efghij"]
    assert chunks == chunker.chunk(parsed)
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert [c.seq for c in chunks] == [0, 1, 2]
    assert all(c.model == document.model and c.doc_type == document.doc_type for c in chunks)
    assert all(c.evidence_units() == {"fx-manual-vi@stest"} for c in chunks)
    assert chunker.config_hash() != FixedSizeChunker(11, 3).config_hash()


def test_source_validation_checksum_timezone_and_format(markdown_file, make_document):
    document = make_document(markdown_file)
    validate_source(markdown_file, document)
    with pytest.raises(IngestionError, match="Checksum"):
        validate_source(markdown_file, document.model_copy(update={"checksum_sha256": "0" * 64}))
    with pytest.raises(IngestionError, match="timezone"):
        validate_source(
            markdown_file,
            document.model_copy(
                update={
                    "retrieved_at": document.retrieved_at.replace(tzinfo=None),
                }
            ),
        )
    with pytest.raises(UnsupportedFormatError):
        validate_source(markdown_file, document.model_copy(update={"format": "html"}))


def test_empty_and_invalid_utf8_markdown(tmp_path, make_document):
    path = tmp_path / "empty.md"
    path.write_bytes(b"\n \t")
    with pytest.raises(IngestionError, match="no usable text"):
        MarkdownParser().parse(path, make_document(path))
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(IngestionError, match="UTF-8"):
        MarkdownParser().parse(path, make_document(path))
