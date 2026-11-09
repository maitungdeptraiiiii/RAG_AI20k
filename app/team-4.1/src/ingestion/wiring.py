"""Dựng chunker và pipeline ingest từ config; dùng chung cho scripts và src/api/real.py."""

from __future__ import annotations

from collections.abc import Callable

from src.core.config import IngestionConfig, Settings, load_ingestion_config, load_prompt
from src.domain.ports import DocumentStore, ImageDescriber
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.chunkers.structured import StructuredChunker
from src.ingestion.figures import FigureProcessor, figure_processing_key
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.om_html import OmHtmlParser
from src.ingestion.parsers.pdf_structured import StructuredPDFParser
from src.ingestion.pipeline import IngestionPipeline


def _chunker(config: IngestionConfig) -> FixedSizeChunker:
    figures = config.figures
    chunker = StructuredChunker if config.chunker == "structured" else FixedSizeChunker
    return chunker(
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        figure_processing=(
            figure_processing_key(figures.prompt.stem, figures.vlm_model)
            if figures.enabled
            else None
        ),
    )


def make_chunker(settings: Settings) -> FixedSizeChunker:
    """Chỉ đọc config, không cần API key: build_index và export-only cũng tính đúng hash."""
    return _chunker(load_ingestion_config(settings.config_path, settings.llm_model))


def build_ingestion(
    settings: Settings,
    store: DocumentStore,
    make_describer: Callable[[Settings], ImageDescriber],
) -> IngestionPipeline:
    """`make_describer` do caller truyền vào để ingestion không import src/generation."""
    config = load_ingestion_config(settings.config_path, settings.llm_model)
    figures = config.figures
    processor = None
    if figures.enabled:
        processor = FigureProcessor(
            config=figures,
            template=load_prompt(figures.prompt)[1],
            describer=make_describer(settings.model_copy(update={"llm_model": figures.vlm_model})),
            store=store,
            output_dir=settings.data_dir / "processed",
        )
    parsers = None
    if config.chunker == "structured":
        pdf = StructuredPDFParser(figures.margin_top_pt, figures.margin_bottom_pt)
        parsers = (pdf, MarkdownParser(), OmHtmlParser())
    return IngestionPipeline(store, _chunker(config), parsers, figures=processor)
