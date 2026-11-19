"""Ingestion service shared by CLI and API; indexing is a separate post-commit step."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from src.core.privacy import mask_counted
from src.domain.documents import Chunk, Document, PageText, WriteStatus
from src.domain.figures import Figure, Icon
from src.domain.ports import Chunker, DocumentStore, Parser
from src.ingestion.errors import IngestionError, UnsupportedFormatError
from src.ingestion.figures import FigureProcessor
from src.ingestion.ocr.reviewed import ReviewedPDFParser
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.pdf import PDFParser
from src.ingestion.validate import validate_parsed, validate_source


@dataclass(frozen=True)
class IngestionResult:
    document: Document
    chunks: list[Chunk]
    num_pages: int
    status: WriteStatus
    warnings: list[str] = field(default_factory=list)
    metadata_updated: bool = False


def _mask_page(page: PageText, counts: Counter[str]) -> PageText:
    """Chỉ đếm trên `text`; `blocks` và `section_path` lặp lại nội dung đó nên không đếm lại."""
    repeated: Counter[str] = Counter()
    blocks = [
        block.model_copy(
            update={
                "header": mask_counted(block.header, repeated),
                "rows": [mask_counted(row, repeated) for row in block.rows],
            }
        )
        for block in page.blocks
    ]
    return page.model_copy(
        update={
            "text": mask_counted(page.text, counts),
            "section_path": [mask_counted(heading, repeated) for heading in page.section_path],
            "blocks": blocks,
        }
    )


def _mask_figure(figure: Figure, counts: Counter[str]) -> Figure:
    """Chỉ mask trường chữ; ID, hash, đường dẫn giữ nguyên vì mẫu số có thể khớp nhầm."""
    description = figure.description
    return figure.model_copy(
        update={
            "callouts": [
                c.model_copy(update={"text": mask_counted(c.text, counts)}) for c in figure.callouts
            ],
            "description": description.model_copy(
                update={
                    "description_vi": mask_counted(description.description_vi, counts),
                    "text_in_image": mask_counted(description.text_in_image, counts),
                    "callout_positions": [
                        p.model_copy(update={"position_vi": mask_counted(p.position_vi, counts)})
                        for p in description.callout_positions
                    ],
                }
            ),
        }
    )


def _mask_icon(icon: Icon, counts: Counter[str]) -> Icon:
    return icon.model_copy(
        update={
            "name_vi": mask_counted(icon.name_vi, counts),
            "description_vi": mask_counted(icon.description_vi, counts),
        }
    )


class IngestionPipeline:
    def __init__(
        self,
        store: DocumentStore,
        chunker: Chunker,
        parsers: tuple[Parser, ...] | None = None,
        figures: FigureProcessor | None = None,
    ) -> None:
        self.store = store
        self.chunker = chunker
        self.parsers = parsers if parsers is not None else (PDFParser(), MarkdownParser())
        self.figures = figures

    def ingest(
        self,
        path: Path,
        document: Document,
        *,
        update_metadata: bool = False,
        describe_figures: bool = True,
    ) -> IngestionResult:
        """`describe_figures=False`: không gọi VLM cho tài liệu có hình chỉ minh họa cho chữ
        (vd. sổ tay PDF có lớp chữ và chú giải đầy đủ). Hình và chú giải vẫn được lưu để trích dẫn
        theo số; hình có chú giải được một chunk `figure_caption` (chữ nguồn, không qua VLM)."""
        validate_source(path, document)
        parser = next((p for p in self.parsers if document.format in p.formats), None)
        if parser is None:
            raise UnsupportedFormatError(f"No parser for {document.format}")
        parsed = (
            parser.parse(path, document, source_validated=True)
            if isinstance(parser, ReviewedPDFParser)
            else parser.parse(path, document)
        )
        # Mask trước khi chunk: số bị cắt ở ranh giới chunk sẽ lọt nếu mask từng chunk
        counts: Counter[str] = Counter()
        parsed = parsed.model_copy(update={"pages": [_mask_page(p, counts) for p in parsed.pages]})
        warnings = validate_parsed(parsed)
        if document.format == "markdown" and any(p.section_id == "~intro" for p in parsed.pages):
            warnings.append(
                "Markdown text before an H1 uses the separate introductory evidence unit ~intro"
            )
        chunks = self.chunker.chunk(parsed)
        if not chunks:
            raise IngestionError("No non-empty chunks produced")
        # VLM chạy trước khi mở transaction ghi DB, lỗi thì không ghi gì
        figures, figure_chunks, icons = (
            self.figures.process(
                path,
                document,
                config_hash=self.chunker.config_hash(),
                start_seq=len(chunks),
                describe=describe_figures,
                parsed=parsed,
                **({"source_validated": True} if parsed.processing_revision else {}),
            )
            if self.figures
            else ([], [], [])
        )
        # Mô tả VLM và chữ trong hình/bảng icon không đi qua parser nên mask riêng
        figures = [_mask_figure(f, counts) for f in figures]
        figure_chunks = [
            c.model_copy(update={"text": mask_counted(c.text, counts)}) for c in figure_chunks
        ]
        icons = [_mask_icon(i, counts) for i in icons]
        if counts:
            summary = ", ".join(f"{label}={n}" for label, n in sorted(counts.items()))
            warnings.append(f"Masked PII: {summary}")
        written = self.store.write(
            document,
            chunks + figure_chunks,
            figures=figures,
            icons=icons,
            update_metadata=update_metadata,
            **(
                {"processing_revision": parsed.processing_revision}
                if parsed.processing_revision
                else {}
            ),
        )
        return IngestionResult(
            document=written.document,
            chunks=written.chunks,
            num_pages=len(parsed.pages),
            status=written.status,
            warnings=warnings,
            metadata_updated=written.metadata_updated,
        )
