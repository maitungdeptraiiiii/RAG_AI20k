"""Dựng chunker và pipeline ingest từ config; dùng chung cho scripts và src/api/real.py."""

from __future__ import annotations

from collections.abc import Callable

from src.core.config import IngestionConfig, Settings, load_ingestion_config, load_prompt
from src.domain.ports import DocumentStore, ImageDescriber
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.chunkers.structured import StructuredChunker
from src.ingestion.figures import FigureProcessor, figure_processing_key
from src.ingestion.ocr.figure_assets import OCRFigureProcessor
from src.ingestion.ocr.reviewed import ReviewedOCRCatalog, ReviewedPDFParser
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.om_html import OmHtmlParser
from src.ingestion.parsers.pdf import PDFParser
from src.ingestion.parsers.pdf_structured import StructuredPDFParser
from src.ingestion.pipeline import IngestionPipeline


def _chunker(config: IngestionConfig, reviewed_ocr_profile=None) -> FixedSizeChunker:
    figures = config.figures
    chunker = StructuredChunker if config.chunker == "structured" else FixedSizeChunker
    return chunker(
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        reviewed_ocr_profile=reviewed_ocr_profile,
        figure_processing=(
            figure_processing_key(figures.prompt.stem, figures.vlm_model)
            if figures.enabled
            else None
        ),
    )


def make_chunker(settings: Settings) -> FixedSizeChunker:
    """Chỉ đọc config, không cần API key: build_index và export-only cũng tính đúng hash."""
    profile = ReviewedOCRCatalog().fingerprint() if settings.reviewed_ocr else None
    return _chunker(load_ingestion_config(settings.config_path, settings.llm_model), profile)


def build_ingestion(
    settings: Settings,
    store: DocumentStore,
    make_describer: Callable[[Settings], ImageDescriber],
    *,
    describe_figures: bool = True,
) -> IngestionPipeline:
    """`make_describer` do caller truyền vào để ingestion không import src/generation."""
    config = load_ingestion_config(settings.config_path, settings.llm_model)
    figures = config.figures
    processor = None
    if figures.enabled:
        processor = FigureProcessor(
            config=figures,
            template=load_prompt(figures.prompt)[1],
            describer=(
                make_describer(settings.model_copy(update={"llm_model": figures.vlm_model}))
                if describe_figures
                else None
            ),
            store=store,
            output_dir=settings.data_dir / "processed",
        )
    parsers = None
    if config.chunker == "structured":
        pdf = StructuredPDFParser(figures.margin_top_pt, figures.margin_bottom_pt)
        parsers = (pdf, MarkdownParser(), OmHtmlParser())
    catalog = ReviewedOCRCatalog() if settings.reviewed_ocr else None
    if catalog:
        if processor is not None:
            processor = OCRFigureProcessor(processor, catalog)
        native = parsers[0] if parsers else PDFParser()
        parsers = (ReviewedPDFParser(native, catalog), MarkdownParser(), OmHtmlParser())
    return IngestionPipeline(
        store,
        _chunker(config, catalog.fingerprint() if catalog else None),
        parsers,
        figures=processor,
    )
