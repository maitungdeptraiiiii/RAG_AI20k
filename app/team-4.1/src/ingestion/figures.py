"""Tìm hình trong PDF, giữ ảnh gốc, ghép nhãn với chú giải, mô tả bằng VLM (DATA-CONTRACT 3.5).

Thứ tự: tìm vùng → render PNG → ghép nhãn bằng code → cache hoặc VLM → chunk `figure_vlm`.
Mô tả nằm trong chunk riêng, không trộn vào chunk text của tài liệu.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

import pymupdf

from src.core.config import FigureConfig
from src.core.errors import LLMError
from src.domain.documents import Chunk, Document, SourceFormat
from src.domain.figures import (
    FIGURE_CHUNKER,
    GENERATED_PREFIX,
    Callout,
    Figure,
    FigureDescription,
    Icon,
)
from src.domain.ports import DocumentStore, ImageDescriber
from src.ingestion.errors import IngestionError
from src.ingestion.icons import (
    IconInstance,
    build_icon_dictionary,
    find_icon_instances,
    link_icons_to_callouts,
)
from src.ingestion.normalize import normalize_text
from src.ingestion.pdf_layout import (
    LEGEND,
    TABLE_PAD_PT,
    PageLayout,
    analyze_page,
    center,
    clip,
    grow,
    in_any,
)

PROCESSING_VERSION = "figure-v2"  # Đổi cách tìm hoặc tạo chunk thì tăng để ra config hash mới
MERGE_GAP_PT = 5  # Sơ đồ vector hay bị tách thành nhiều cụm sát nhau
FULL_WIDTH_RATIO = 0.8  # Nét thẳng gần hết bề ngang là đường kẻ trang, không phải hình
LABEL = re.compile(r"^([A-Z]|\d{1,2})$")


def _merge(rects: list[pymupdf.Rect]) -> list[pymupdf.Rect]:
    merged = list(rects)
    while True:
        for i, j in combinations(range(len(merged)), 2):
            if grow(merged[i], MERGE_GAP_PT).intersects(merged[j]):
                merged[i] = merged[i] | merged.pop(j)
                break
        else:
            return merged


def find_regions(
    page: pymupdf.Page, layout: PageLayout, config: FigureConfig
) -> list[pymupdf.Rect]:
    """Vùng hình trong thân trang, gồm hình vector và ảnh bitmap, theo thứ tự đọc.

    Bảng và hộp cảnh báo nằm ngoài vùng hình: thiếu bước này, hộp cảnh báo dính vào hình bên cạnh
    (trang 54 của Theon) và tem nhãn trong bảng gộp thành một hình (trang 73).
    """
    body = pymupdf.Rect(
        layout.rect.x0,
        layout.rect.y0 + config.margin_top_pt,
        layout.rect.x1,
        layout.rect.y1 - config.margin_bottom_pt,
    )
    excluded = [table.bbox for table in layout.tables] + layout.boxes
    drawings = []
    for drawing in layout.drawings:
        rect = clip(drawing["rect"], body)
        if rect is None or (rect.width < 0.1 and rect.height < 0.1):
            continue
        is_rule = not drawing["curves"] and rect.width >= FULL_WIDTH_RATIO * body.width
        if not is_rule and not in_any(rect, excluded, TABLE_PAD_PT):
            drawings.append({**drawing, "rect": rect})

    regions = []
    curved = [d for d in drawings if d["curves"]]
    if curved:  # Cụm chỉ có nét thẳng bị bỏ, không cần gom cụm cho trang chỉ có khung
        for cluster in page.cluster_drawings(drawings=drawings):
            grown = grow(cluster, 0.5)
            if any(grown.contains(d["rect"]) for d in curved):
                regions.append(pymupdf.Rect(cluster))
    for image in layout.images:
        if center(image) in body and not in_any(image, excluded, TABLE_PAD_PT):
            regions.append(image & body)

    kept = [
        rect
        for rect in _merge(regions)
        if rect.width >= config.min_size_pt and rect.height >= config.min_size_pt
    ]
    return sorted(kept, key=lambda rect: (rect.y0, rect.x0))


def read_legend(pdf: pymupdf.Document, pdf_page: int) -> dict[str, str]:
    """Dòng chú giải `X. ...` ở trang có hình và trang kế tiếp; nhãn lặp lấy lần đầu."""
    legend: dict[str, str] = {}
    for index in (pdf_page - 1, pdf_page):
        if index >= len(pdf):
            break
        text, _ = normalize_text(pdf[index].get_text(), f"PDF page {index + 1}")
        for line in text.splitlines():
            if match := LEGEND.match(line.strip()):
                legend.setdefault(match[1], match[2].strip())
    return legend


def match_callouts(
    words: list[tuple], legend: dict[str, str], region: pymupdf.Rect
) -> tuple[list[Callout], list[str]]:
    """Nhãn trong hình ↔ chú giải, làm bằng code nên là nội dung nguồn."""
    labels = [
        word[4]
        for word in words
        if LABEL.match(word[4]) and pymupdf.Rect(word[:4]).intersects(region)
    ]
    callouts, issues = [], []
    for label in sorted(set(labels), key=lambda v: (v.isdigit(), v.zfill(2))):
        if label in legend:
            callouts.append(Callout(label=label, text=legend[label]))
        else:
            issues.append(f"label_without_legend:{label}")
    issues += [f"duplicate_label:{label}" for label, n in Counter(labels).items() if n > 1]
    return callouts, issues


def description_schema(labels: list[str]) -> dict[str, Any]:
    """Giới hạn `label` theo danh sách nhãn thật để VLM không tự thêm nhãn."""
    label: dict[str, Any] = {"type": "string"}
    if labels:
        label["enum"] = labels
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["description_vi", "callout_positions", "text_in_image"],
        "properties": {
            "description_vi": {"type": "string"},
            "callout_positions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["label", "position_vi"],
                    "properties": {"label": label, "position_vi": {"type": "string"}},
                },
            },
            "text_in_image": {"type": "string"},
        },
    }


def build_prompt(template: str, document: Document, pdf_page: int, callouts: list[Callout]) -> str:
    lines = "\n".join(f"- {c.label}: {c.text}" for c in callouts) or "(hình không có nhãn)"
    return template.format(title=document.title, page=pdf_page, callouts=lines)


def build_chunk_text(figure: Figure) -> str:
    """Dòng đầu luôn là dấu hiệu AI sinh; `figure_id` để tra ngược ảnh gốc."""
    parts = [
        GENERATED_PREFIX,
        f"Hình {figure.figure_id}, trang {figure.pdf_page}.",
        figure.description.description_vi,
    ]
    positions = {p.label: p.position_vi for p in figure.description.callout_positions}
    for callout in figure.callouts:
        position = positions.get(callout.label)
        parts.append(f"{callout.label}: {callout.text}" + (f" ({position})" if position else ""))
    if figure.description.text_in_image:
        parts.append(f"Chữ trong hình: {figure.description.text_in_image}")
    return "\n".join(parts)


@dataclass(frozen=True)
class _Extracted:
    """Một vùng hình đã render, chờ mô tả."""

    figure_id: str
    pdf_page: int
    bbox: list[float]
    image_path: str
    png: bytes
    sha256: str
    callouts: list[Callout]
    issues: list[str]
    prompt: str


@dataclass(frozen=True)
class FigureProcessor:
    """Một bộ xử lý cho mọi PDF; `describer` là VLM, `store` là cache mô tả."""

    config: FigureConfig
    template: str
    describer: ImageDescriber
    store: DocumentStore
    output_dir: Path  # DATA_DIR/processed

    def _describe(self, item: _Extracted) -> FigureDescription:
        cached = self.store.find_figure_description(
            item.sha256, self.config.prompt.stem, self.describer.model
        )
        if cached is not None:
            return cached
        try:
            schema = description_schema([c.label for c in item.callouts])
            raw = self.describer.describe_image(item.prompt, item.png, schema)
            return FigureDescription.model_validate_json(raw)
        except (LLMError, ValueError) as exc:  # ValueError: JSON sai hoặc sai schema
            raise IngestionError(f"Mô tả hình thất bại, chưa ghi gì vào DB: {exc}") from exc

    def _extract(
        self, path: Path, document: Document
    ) -> tuple[list[_Extracted], list[IconInstance]]:
        extracted, icons = [], []
        with pymupdf.open(path) as pdf:
            for page in pdf:
                layout = analyze_page(page)
                icons += find_icon_instances(page, layout, self.config.render_dpi)
                regions = find_regions(page, layout, self.config)
                if not regions:
                    continue
                pdf_page = page.number + 1
                legend = read_legend(pdf, pdf_page)
                for order, region in enumerate(regions, start=1):
                    area = clip(grow(region, self.config.bbox_padding_pt), page.rect)
                    png = page.get_pixmap(dpi=self.config.render_dpi, clip=area).tobytes("png")
                    name = f"fig-{pdf_page:03d}-{order:02d}"
                    relative = f"figures/{document.doc_id}/{name}.png"
                    target = self.output_dir / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(png)
                    callouts, issues = match_callouts(layout.words, legend, region)
                    extracted.append(
                        _Extracted(
                            figure_id=f"{document.doc_id}#{name}",
                            pdf_page=pdf_page,
                            bbox=[round(value, 2) for value in region],
                            image_path=relative,
                            png=png,
                            sha256=hashlib.sha256(png).hexdigest(),
                            callouts=callouts,
                            issues=issues,
                            prompt=build_prompt(self.template, document, pdf_page, callouts),
                        )
                    )
        return extracted, icons

    def process(
        self, path: Path, document: Document, *, config_hash: str, start_seq: int
    ) -> tuple[list[Figure], list[Chunk], list[Icon]]:
        """Trả hình, chunk mô tả theo thứ tự trang và từ điển icon; không ghi DB, chỉ ghi PNG."""
        if document.format != SourceFormat.PDF:
            return [], [], []
        extracted, instances = self._extract(path, document)
        with ThreadPoolExecutor(max_workers=self.config.vlm_workers) as pool:
            descriptions = list(pool.map(self._describe, extracted))
        figures: list[Figure] = []
        chunks: list[Chunk] = []
        for item, description in zip(extracted, descriptions, strict=True):
            labels = {c.label for c in item.callouts}
            said = {p.label for p in description.callout_positions}
            figure = Figure(
                figure_id=item.figure_id,
                doc_id=document.doc_id,
                pdf_page=item.pdf_page,
                bbox=item.bbox,
                image_path=item.image_path,
                image_sha256=item.sha256,
                callouts=item.callouts,
                callout_issues=item.issues
                + [f"vlm_unknown_label:{label}" for label in sorted(said - labels)]
                + [f"vlm_missing_label:{label}" for label in sorted(labels - said)],
                description=description,
                vlm_model=self.describer.model,
                prompt_version=self.config.prompt.stem,
            )
            seq = start_seq + len(chunks)
            figures.append(figure)
            chunks.append(
                Chunk(
                    chunk_id=f"{document.doc_id}#{config_hash}#{seq:05d}",
                    doc_id=document.doc_id,
                    seq=seq,
                    text=build_chunk_text(figure),
                    page_start=item.pdf_page,
                    page_end=item.pdf_page,
                    chunker=FIGURE_CHUNKER,
                    chunk_config_hash=config_hash,
                    doc_type=document.doc_type,
                    model=document.model,
                    model_year=document.model_year,
                    language=document.language,
                )
            )
        icons = link_icons_to_callouts(
            build_icon_dictionary(instances, document, self.output_dir), figures
        )
        return figures, chunks, icons


def figure_processing_key(prompt_version: str, vlm_model: str) -> str:
    """Giá trị đưa vào chunk config; đổi prompt hoặc model thì ra bộ chunk mới."""
    return json.dumps([PROCESSING_VERSION, prompt_version, vlm_model])
