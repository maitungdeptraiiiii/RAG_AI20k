"""Tìm hình trong PDF, giữ ảnh gốc, ghép nhãn với chú giải, mô tả bằng VLM (DATA-CONTRACT 3.5).

Thứ tự: tìm vùng → render PNG → ghép nhãn bằng code → cache hoặc VLM → chunk `figure_vlm`.
Mô tả nằm trong chunk riêng, không trộn vào chunk text của tài liệu.
"""

from __future__ import annotations

import hashlib
import json
import logging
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
from src.domain.documents import Chunk, Document, ParsedDocument, SourceFormat
from src.domain.figures import (
    BADGE_MISMATCH,
    FIGURE_CAPTION_CHUNKER,
    FIGURE_CHUNKER,
    GENERATED_PREFIX,
    HTML_LEGEND,
    NO_VLM,
    PAGE_LEGEND,
    STEP_CAPTION,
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
from src.ingestion.om_figures import image_file, read_figures
from src.ingestion.pdf_layout import (
    LABEL,
    LEGEND,
    TABLE_PAD_PT,
    PageLayout,
    analyze_page,
    center,
    clip,
    grow,
    in_any,
)

logger = logging.getLogger(__name__)

LABEL_LINE = re.compile(r"^([A-Z]|\d{1,2})\.?$")  # Nhãn chú giải đứng riêng một dòng
# Dòng đã ghép theo vị trí (`page_rows`): nhãn số và nội dung cùng hàng, có thể không có dấu chấm
ROW_LEGEND = re.compile(r"^(\d{1,2})\.?\s+(\D.*)$")
LEGEND_ENTRY_MAX_CHARS = 80  # Mục chú giải là cụm danh từ ngắn; dài hơn thường là câu hướng dẫn
TITLE_GAP_PT = 40  # Tiêu đề hình nằm sát trên hình trong khoảng này
TITLE_MAX_CHARS = 90
STEP_CAPTION_GAP_PT = 20  # Dòng "N. …" cách mép trên hình không quá khoảng này là chú thích bước
ROW_GAP_PT = 20  # Hai đoạn chữ cùng hàng cách nhau ít hơn khoảng này thì ghép thành một dòng
PROCESSING_VERSION = "figure-v3"  # Đổi cách tìm hoặc tạo chunk thì tăng để ra config hash mới
MERGE_GAP_PT = 5  # Sơ đồ vector hay bị tách thành nhiều cụm sát nhau
FULL_WIDTH_RATIO = 0.8  # Nét thẳng gần hết bề ngang là đường kẻ trang, không phải hình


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


def _legend_entries(
    lines: list[str], page_number: int | None = None, *, rows: bool = False
) -> dict[str, str]:
    """Mục `X. nội dung` (một dòng) hoặc `X`/`X.` rồi nội dung ở dòng sau; nhãn lặp lấy lần đầu.
    `rows`: dòng ghép theo vị trí, nhận thêm `N nội dung` không có dấu chấm."""
    found: dict[str, str] = {}
    for i, line in enumerate(lines):
        if (match := LEGEND.match(line)) or (rows and (match := ROW_LEGEND.match(line))):
            label, entry = match[1], match[2].strip()
        elif (
            not rows  # Dòng ghép theo vị trí đã gộp nhãn với nội dung
            and (match := LABEL_LINE.match(line))
            and i + 1 < len(lines)
            and not LABEL_LINE.match(lines[i + 1])
        ):
            label, entry = match[1], lines[i + 1]
        else:
            continue
        if label == str(page_number) and i in (0, len(lines) - 1):
            continue  # Số trang in ở dòng đầu hoặc cuối trang
        found.setdefault(label, entry)
    return found


def _keep_legend(found: dict[str, str]) -> dict[str, str]:
    """Nhãn số chỉ giữ dãy liên tiếp từ 1; dãy mà đa số mục là câu văn (kết thúc bằng dấu chấm
    hoặc dài) là danh sách bước, không phải chú giải. Nhãn chữ giữ nguyên."""
    run = []
    while str(len(run) + 1) in found:
        run.append(str(len(run) + 1))
    steps = sum(found[k].endswith(".") or len(found[k]) > LEGEND_ENTRY_MAX_CHARS for k in run)
    numbers = run if steps * 2 <= len(run) else []
    return {k: v for k, v in found.items() if k in numbers or not k.isdigit()}


def read_legend(pdf: pymupdf.Document, pdf_page: int) -> dict[str, str]:
    """Chú giải ở trang có hình và trang kế tiếp, dùng cho nhãn số có trong lớp chữ của hình.

    Nhận kiểu một dòng và kiểu hai dòng (như sổ tay President); bỏ số trang.
    """
    found: dict[str, str] = {}
    for index in (pdf_page - 1, pdf_page):
        if index >= len(pdf):
            break
        text, _ = normalize_text(pdf[index].get_text(), f"PDF page {index + 1}")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for label, entry in _legend_entries(lines, index + 1).items():
            found.setdefault(label, entry)
    return _keep_legend(found)


Row = tuple[pymupdf.Rect, str]


def page_rows(page: pymupdf.Page) -> list[Row]:
    """Dòng chữ kèm vị trí; các đoạn cùng hàng sát nhau (vd. `1` và nội dung) ghép thành một."""
    lines = [
        (pymupdf.Rect(line["bbox"]), "".join(span["text"] for span in line["spans"]).strip())
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
    ]
    rows: list[tuple[pymupdf.Rect, list[str]]] = []
    for rect, text in sorted((x for x in lines if x[1]), key=lambda x: x[0].x0):
        for i, (row, parts) in enumerate(rows):
            overlap = min(row.y1, rect.y1) - max(row.y0, rect.y0)
            if (
                overlap >= 0.5 * min(row.height, rect.height)
                and -1 <= rect.x0 - row.x1 < ROW_GAP_PT
            ):
                rows[i] = (row | rect, [*parts, text])
                break
        else:
            rows.append((pymupdf.Rect(rect), [text]))
    page_label = f"PDF page {page.number + 1}"
    return [
        (rect, normalize_text(" ".join(parts), page_label)[0])
        for rect, parts in sorted(rows, key=lambda r: (r[0].y0, r[0].x0))
    ]


def _same_column(a: pymupdf.Rect, b: pymupdf.Rect) -> bool:
    return a.x0 < b.x1 and a.x1 > b.x0


def _numbered(text: str) -> re.Match[str] | None:
    """`N. nội dung`, bỏ ký hiệu đầu dòng (■, ►) nếu có."""
    match = LEGEND.match(text.lstrip("■►• ").strip())
    return match if match and match[1].isdigit() else None


def step_caption_row(rows: list[Row], region: pymupdf.Rect) -> int | None:
    """Chỉ số dòng `N. nội dung` nằm sát ngay trên hình, cùng cột: hình minh họa bước/mục N."""
    near = [
        i
        for i, (rect, _) in enumerate(rows)
        if region.y0 - STEP_CAPTION_GAP_PT <= rect.y1 <= region.y0 + 2
        and _same_column(rect, region)
    ]
    if not near:
        return None
    i = max(near, key=lambda i: rows[i][0].y1)  # Dòng gần hình nhất
    return i if _numbered(rows[i][1]) else None


def _title_above(rows: list[Row], region: pymupdf.Rect, caption: int | None) -> str:
    """Dòng ngắn không đánh số sát trên hình, cùng cột: tiêu đề hình; không có thì rỗng."""
    near = [
        (rect, text)
        for j, (rect, text) in enumerate(rows)
        if j != caption
        and region.y0 - TITLE_GAP_PT <= rect.y1 <= region.y0 + 2
        and _same_column(rect, region)
        and len(text) <= TITLE_MAX_CHARS
        and not _numbered(text)
    ]
    return max(near, key=lambda row: row[0].y1)[1] if near else ""


def _step_detail(rows: list[Row], caption: int, regions: list[pymupdf.Rect]) -> str:
    """Câu hướng dẫn của bước: dòng đầu tiên sau dòng `N. …`, cùng cột, không thuộc hình nào,
    không phải bước khác."""
    head = rows[caption][0]
    for rect, text in rows[caption + 1 :]:
        if rect.y0 < head.y1 or not _same_column(rect, head):
            continue
        if any(rect.intersects(r) for r in regions):
            continue
        return "" if _numbered(text) else text
    return ""


def caption_text(header: str, figure: Figure, title: str = "", detail: str = "") -> str:
    """Chữ của chunk `figure_caption`: ngữ cảnh mục, tiêu đề hình, chú giải; toàn chữ nguồn."""
    lines = list(dict.fromkeys(line for line in header.split("\n") if line.strip()))
    if STEP_CAPTION in figure.callout_issues:
        step = figure.callouts[0]
        lines.append(f"Hình minh họa bước {step.label}: {step.text}")
        if detail:
            lines.append(detail)
        return "\n".join(lines)
    if title and title not in lines:
        lines.append(f"Hình: {title}")
    lines.append("Chú giải hình:")
    lines += [f"{c.label}. {c.text}" for c in figure.callouts]
    return "\n".join(lines)


def legend_after(
    rows: list[Row],
    regions: list[pymupdf.Rect],
    region: pymupdf.Rect,
    width: float,
    next_page: tuple[list[Row], list[pymupdf.Rect]] | None = None,
) -> dict[str, str]:
    """Chú giải của hình: các dòng đi sau hình theo thứ tự đọc (trang → cột → từ trên xuống),
    tới hình kế tiếp; xét trang này và trang sau. Chú giải đứng trước hình thuộc hình trước đó.
    `rows` đã bỏ các dòng là chú thích bước.
    """

    def key(rect: pymupdf.Rect, page: int) -> tuple[int, int, float]:
        return page, int(rect.x0 >= width / 2 - 10), rect.y0

    pages = [(0, rows, regions)] + ([(1, *next_page)] if next_page else [])
    items: list[tuple[tuple[int, int, float], str | None]] = []
    for page, page_rows_, page_regions in pages:
        items += [(key(r, page), None) for r in page_regions]  # None: một hình, điểm dừng
        items += [(key(r, page), text) for r, text in page_rows_ if not r.intersects(region)]
    start = key(region, 0)
    lines = []
    for item_key, text in sorted(items, key=lambda item: item[0]):
        if item_key <= start:
            continue
        if text is None:
            break
        lines.append(text)
    return _keep_legend(_legend_entries(lines, rows=True))


def _labels_in(words: list[tuple], region: pymupdf.Rect) -> bool:
    return any(LABEL.match(w[4]) and pymupdf.Rect(w[:4]).intersects(region) for w in words)


def match_callouts(
    words: list[tuple],
    legend: dict[str, str],
    region: pymupdf.Rect,
    *,
    page_legend: dict[str, str] | None = None,
) -> tuple[list[Callout], list[str]]:
    """Nhãn trong hình ↔ chú giải, làm bằng code nên là nội dung nguồn.

    `page_legend`: chú giải đi ngay sau một hình bitmap (`legend_after`), dùng khi số chú thích
    là pixel, không có trong lớp chữ. Khi đó gán cả chú giải đó cho hình, kèm cờ `PAGE_LEGEND`
    để biết chưa khớp từng số với vị trí.
    """
    labels = [
        word[4]
        for word in words
        if LABEL.match(word[4]) and pymupdf.Rect(word[:4]).intersects(region)
    ]
    if not labels and page_legend:
        ordered = sorted(page_legend, key=lambda v: (v.isdigit(), v.zfill(2)))
        return [Callout(label=k, text=page_legend[k]) for k in ordered], [PAGE_LEGEND]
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
    title: str = ""  # Dòng tiêu đề sát trên hình (vd. `CÁC VỊ TRÍ QUAN TRỌNG…`), nếu có
    step_detail: str = ""  # Hình minh họa bước: câu hướng dẫn ngay sau dòng `N. …`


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
            pages = []
            for page in pdf:
                layout = analyze_page(page)
                icons += find_icon_instances(page, layout, self.config.render_dpi)
                pages.append((page, layout, find_regions(page, layout, self.config)))
            rows = [
                page_rows(page) if regions or (i and pages[i - 1][2]) else []
                for i, (page, _, regions) in enumerate(pages)
            ]
            # Dòng chú thích bước của mỗi hình (chỉ hình không có nhãn số trong lớp chữ)
            captions = [
                {
                    order: step_caption_row(rows[i], region)
                    for order, region in enumerate(regions)
                    if not _labels_in(layout.words, region)
                }
                for i, (_, layout, regions) in enumerate(pages)
            ]

            def free_rows(i: int) -> list[Row]:
                used = {row for row in captions[i].values() if row is not None}
                return [row for j, row in enumerate(rows[i]) if j not in used]

            for i, (page, layout, regions) in enumerate(pages):
                if not regions:
                    continue
                pdf_page = i + 1
                legend = read_legend(pdf, pdf_page)
                next_page = (free_rows(i + 1), pages[i + 1][2]) if i + 1 < len(pages) else None
                for order, region in enumerate(regions, start=1):
                    area = clip(grow(region, self.config.bbox_padding_pt), page.rect)
                    png = page.get_pixmap(dpi=self.config.render_dpi, clip=area).tobytes("png")
                    name = f"fig-{pdf_page:03d}-{order:02d}"
                    relative = f"figures/{document.doc_id}/{name}.png"
                    target = self.output_dir / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(png)
                    caption = captions[i].get(order - 1)
                    title, detail = _title_above(rows[i], region, caption), ""
                    if caption is not None:
                        detail = _step_detail(rows[i], caption, regions)
                        match = _numbered(rows[i][caption][1])
                        callouts = [Callout(label=match[1], text=match[2].strip())]
                        issues = [STEP_CAPTION]
                    else:
                        bitmap = sum(
                            (im & region).get_area()
                            for im in layout.images
                            if im.intersects(region)
                        )
                        callouts, issues = match_callouts(
                            layout.words,
                            legend,
                            region,
                            page_legend=legend_after(
                                free_rows(i), regions, region, page.rect.width, next_page
                            )
                            if bitmap * 2 >= region.get_area()
                            else None,
                        )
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
                            title=title,
                            step_detail=detail,
                        )
                    )
        return extracted, icons

    def _html_figures(self, path: Path, document: Document) -> list[Figure]:
        """Hình sách HTML (`om_figures`), ảnh lấy từ `raw/<doc_id>/images/` do fetch_om tải.

        Không gọi VLM. Dòng thứ i của bảng chú giải là số i. Ảnh số được kiểm tra: mỗi ảnh (theo
        SHA-256) lấy thứ tự dòng hay gặp nhất trong tài liệu làm chuẩn; bảng có ảnh lệch chuẩn
        (vd. bảng nối tiếp bắt đầu từ số 2) thì bỏ chú giải của hình đó.
        """
        folder = path.parent / document.doc_id / "images"
        found = read_figures(path.read_text(encoding="utf-8"))

        def digest(url: str) -> str | None:
            file = folder / image_file(url)
            return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None

        badges = [[digest(row.badge_url) for row in figure.legend] for figure in found]
        seen: dict[str, Counter[int]] = {}
        for hashes in badges:
            for i, value in enumerate(hashes, start=1):
                if value is not None:
                    seen.setdefault(value, Counter())[i] += 1
        usual = {value: rows.most_common(1)[0][0] for value, rows in seen.items()}
        figures, missing = [], 0
        for figure, hashes in zip(found, badges, strict=True):
            source = folder / image_file(figure.url)
            if not source.is_file():
                missing += 1
                continue
            data = source.read_bytes()
            name = f"{figure.section_id}-{figure.order:02d}"
            relative = f"figures/{document.doc_id}/{name}{source.suffix}"
            target = self.output_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            callouts, issues = [], []
            if hashes and all(
                h is not None and usual[h] == i for i, h in enumerate(hashes, start=1)
            ):
                callouts = [
                    Callout(label=str(i), text=row.text)
                    for i, row in enumerate(figure.legend, start=1)
                ]
                issues = [HTML_LEGEND]
            elif hashes:
                issues = [BADGE_MISMATCH]
            figures.append(
                Figure(
                    figure_id=f"{document.doc_id}#{name}",
                    doc_id=document.doc_id,
                    section_id=figure.section_id,
                    image_path=relative,
                    image_sha256=hashlib.sha256(data).hexdigest(),
                    callouts=callouts,
                    callout_issues=issues,
                    description=FigureDescription(description_vi=""),
                    vlm_model=NO_VLM,
                    prompt_version=NO_VLM,
                )
            )
        if missing:
            logger.warning(
                "%s: %d hình chưa có ảnh trong %s; chạy fetch_om --images-only",
                document.doc_id,
                missing,
                folder,
            )
        return figures

    def process(
        self,
        path: Path,
        document: Document,
        *,
        config_hash: str,
        start_seq: int,
        describe: bool = True,
        parsed: ParsedDocument | None = None,
    ) -> tuple[list[Figure], list[Chunk], list[Icon]]:
        """Trả hình, chunk riêng của hình và từ điển icon; không ghi DB, chỉ ghi PNG.

        `describe=False`: không gọi VLM. Hình có chú giải (hoặc chú thích bước) được một chunk
        `figure_caption` gồm ngữ cảnh mục trong `parsed` và chú giải; `Figure.chunk_id` trỏ tới
        chunk đó. Hình không có chữ nguồn thì không có chunk (`chunk_id=None`).
        """
        captions = _Captions(document, config_hash, start_seq, parsed)
        if document.format == SourceFormat.HTML:
            return captions.attach(self._html_figures(path, document)), captions.chunks, []
        if document.format != SourceFormat.PDF:
            return [], [], []
        extracted, instances = self._extract(path, document)
        if not describe:
            figures = captions.attach(
                [
                    Figure(
                        figure_id=item.figure_id,
                        doc_id=document.doc_id,
                        pdf_page=item.pdf_page,
                        bbox=item.bbox,
                        image_path=item.image_path,
                        image_sha256=item.sha256,
                        callouts=item.callouts,
                        callout_issues=item.issues,
                        description=FigureDescription(description_vi=""),
                        vlm_model=NO_VLM,
                        prompt_version=NO_VLM,
                    )
                    for item in extracted
                ],
                extracted,
            )
            icons = link_icons_to_callouts(
                build_icon_dictionary(instances, document, self.output_dir), figures
            )
            return figures, captions.chunks, icons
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
            chunk_id = f"{document.doc_id}#{config_hash}#{seq:05d}"
            figures.append(figure.model_copy(update={"chunk_id": chunk_id}))
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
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


class _Captions:
    """Tạo chunk `figure_caption` cho hình có chữ nguồn và gắn `chunk_id` vào hình."""

    def __init__(
        self, document: Document, config_hash: str, start_seq: int, parsed: ParsedDocument | None
    ) -> None:
        self.document, self.config_hash, self.start_seq = document, config_hash, start_seq
        pages = parsed.pages if parsed else []
        self._by_page = {p.page: p for p in pages if p.page is not None}
        self._by_section = {p.section_id: p for p in pages if p.section_id}
        self.chunks: list[Chunk] = []

    def _header(self, figure: Figure) -> tuple[str, list[str]]:
        if figure.section_id is not None:
            page = self._by_section.get(figure.section_id)
            path = page.section_path if page else [self.document.title]  # Citation cần mục
            return " › ".join(x for x in path if x), path
        page = self._by_page.get(figure.pdf_page)
        if page is None:
            return "", []
        # Header khối đầu tiên có ngữ cảnh; không có thì dòng đầu trang (tên chương), bỏ số trang
        header = next((b.header for b in page.blocks if b.header.strip()), "")
        if not header and page.text.strip():
            header = re.sub(r"^\d+\s*\|?\s*", "", page.text.strip().split("\n", 1)[0])
        return header, []

    def attach(
        self, figures: list[Figure], extracted: list[_Extracted] | None = None
    ) -> list[Figure]:
        out = []
        for i, figure in enumerate(figures):
            if not figure.callouts:
                out.append(figure)
                continue
            item = extracted[i] if extracted else None
            header, path = self._header(figure)
            seq = self.start_seq + len(self.chunks)
            chunk_id = f"{self.document.doc_id}#{self.config_hash}#{seq:05d}"
            self.chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    doc_id=self.document.doc_id,
                    seq=seq,
                    text=caption_text(
                        header,
                        figure,
                        item.title if item else "",
                        item.step_detail if item else "",
                    ),
                    page_start=figure.pdf_page,
                    page_end=figure.pdf_page,
                    section_path=path,
                    section_id=figure.section_id,
                    chunker=FIGURE_CAPTION_CHUNKER,
                    chunk_config_hash=self.config_hash,
                    doc_type=self.document.doc_type,
                    model=self.document.model,
                    model_year=self.document.model_year,
                    language=self.document.language,
                )
            )
            out.append(figure.model_copy(update={"chunk_id": chunk_id}))
        return out


def figure_processing_key(prompt_version: str, vlm_model: str) -> str:
    """Giá trị đưa vào chunk config; đổi prompt hoặc model thì ra bộ chunk mới."""
    return json.dumps([PROCESSING_VERSION, prompt_version, vlm_model])
