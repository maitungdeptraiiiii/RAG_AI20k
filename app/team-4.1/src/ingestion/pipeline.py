"""Ingestion service shared by CLI and API; indexing is a separate post-commit step."""

from dataclasses import dataclass, field
from pathlib import Path

from src.domain.documents import Chunk, Document
from src.domain.ports import Chunker, DocumentStore, Parser
from src.ingestion.errors import IngestionError, UnsupportedFormatError
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.pdf import PDFParser
from src.ingestion.validate import validate_parsed, validate_source


@dataclass(frozen=True)
class IngestionResult:
    document: Document
    chunks: list[Chunk]
    num_pages: int
    duplicate: bool
    warnings: list[str] = field(default_factory=list)


class IngestionPipeline:
    def __init__(
        self, store: DocumentStore, chunker: Chunker, parsers: tuple[Parser, ...] | None = None
    ) -> None:
        self.store = store
        self.chunker = chunker
        self.parsers = parsers if parsers is not None else (PDFParser(), MarkdownParser())

    def ingest(self, path: Path, document: Document) -> IngestionResult:
        validate_source(path, document)
        parser = next((p for p in self.parsers if document.format in p.formats), None)
        if parser is None:
            raise UnsupportedFormatError(f"No parser for {document.format}")
        parsed = parser.parse(path, document)
        warnings = validate_parsed(parsed)
        if document.format == "markdown" and parsed.pages[0].section_path == [document.title]:
            warnings.append(
                "Markdown introductory text uses the document title as its root section"
            )
        chunks = self.chunker.chunk(parsed)
        if not chunks:
            raise IngestionError("No non-empty chunks produced")
        stored = self.store.add(document, chunks)
        if not stored:
            existing = next(
                (
                    d
                    for d in self.store.list_documents()
                    if d.checksum_sha256 == document.checksum_sha256
                ),
                None,
            )
            if existing is None:
                raise IngestionError("Duplicate document disappeared; retry ingestion")
            document = existing
            chunks = self.store.list_chunks(existing.doc_id)
            if any(c.chunk_config_hash != self.chunker.config_hash() for c in chunks):
                warnings.append(
                    "Duplicate content retains existing chunks; re-chunking is not automatic"
                )
        return IngestionResult(
            document=document,
            chunks=chunks,
            num_pages=len(parsed.pages),
            duplicate=not stored,
            warnings=warnings,
        )
