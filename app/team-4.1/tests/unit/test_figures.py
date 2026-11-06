"""PDF tự tạo và VLM giả: không gọi API, không dùng tài liệu VinFast."""

import json
from dataclasses import replace
from unittest.mock import Mock

import pymupdf
import pytest

from src.core.config import FigureConfig, Settings, load_ingestion_config
from src.core.errors import LLMError
from src.domain.documents import DocumentWriteResult
from src.domain.figures import (
    FIGURE_CHUNKER,
    GENERATED_PREFIX,
    Callout,
    Figure,
    FigureDescription,
    Icon,
    IconOccurrence,
)
from src.domain.ports import DocumentStore, ImageDescriber
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.errors import IngestionError
from src.ingestion.figures import (
    FigureProcessor,
    description_schema,
    find_regions,
    match_callouts,
    read_legend,
)
from src.ingestion.icons import (
    _distinct_words,
    build_icon_dictionary,
    find_icon_instances,
    link_icons_to_callouts,
)
from src.ingestion.pdf_layout import Table, analyze_page
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.wiring import build_ingestion, make_chunker

WEEK_1_HASH = "5c941c6d"  # Hash của snapshot tuần 1, evaluation đang gắn với giá trị này


class FakeDescriber:
    model = "fake/vlm"

    def __init__(self, positions=(("A", "bên trái"),), error=None):
        self.positions = positions
        self.error = error
        self.calls = []

    def describe_image(self, prompt, png, schema):
        self.calls.append(prompt)
        self.schema = schema
        if self.error:
            raise self.error
        return json.dumps(
            {
                "description_vi": "Hình tròn có nhãn.",
                "callout_positions": [{"label": k, "position_vi": v} for k, v in self.positions],
                "text_in_image": "",
            }
        )


def fake_store():
    """Lưu mô tả như bảng figures để kiểm tra cache giữa hai lần ingest."""
    store = Mock(spec=DocumentStore)
    saved = {}

    def write(document, chunks, *, figures=(), icons=(), update_metadata=False):
        saved.update({(f.image_sha256, f.prompt_version, f.vlm_model): f for f in figures})
        return DocumentWriteResult(document=document, chunks=chunks, status="stored")

    def find(sha, version, model):
        figure = saved.get((sha, version, model))
        return figure.description if figure else None

    store.write.side_effect = write
    store.find_figure_description.side_effect = find
    return store


@pytest.fixture
def figure_pdf(tmp_path):
    """Trang 1: hình vector nhãn A, B và một dấu nhỏ. Trang 2: chú giải, chỉ có A."""
    path = tmp_path / "figure.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_text((50, 80), "Synthetic section text")
        shape = page.new_shape()
        shape.draw_circle((300, 300), 100)
        shape.finish(color=(0, 0, 0))
        shape.draw_circle((60, 700), 5)  # Nhỏ hơn min_size_pt
        shape.finish(color=(0, 0, 0))
        shape.commit()
        page.insert_text((240, 300), "A")
        page.insert_text((340, 300), "B")
        page = pdf.new_page(width=600, height=800)
        page.insert_text((50, 80), "A. Synthetic warning light")
        pdf.save(path)
    return path


def regions_of(page):
    return find_regions(page, analyze_page(page), FigureConfig())


def icon_png(variant=0):
    """PNG nhỏ có hình rõ như icon thật: vòng tròn hoặc dấu nhân."""
    size = 64
    samples = bytearray()
    for y in range(size):
        for x in range(size):
            ring = 12**2 < (x - 32) ** 2 + (y - 32) ** 2 < 26**2
            cross = abs(x - y) < 8 or abs(x + y - size) < 8
            dark = ring if variant == 0 else cross
            samples += bytes([0 if dark else 255] * 3)
    return pymupdf.Pixmap(pymupdf.csRGB, size, size, bytes(samples), False).tobytes("png")


def icon_table(page):
    """Trang có bảng ba cột, dựng sẵn `Table`: find_tables không bắt được khung PDF tự tạo."""
    rows = [
        (icon_png(), "Den xi-nhan trai", "Nhap nhay ben trai"),
        (icon_png(), "Den xi-nhan trai", "Lap lai dung icon"),
        (icon_png(1), "Den xi-nhan phai", "Nhap nhay ben phai"),
        (icon_png(1), "", ""),
    ]
    cells = []
    for index, (png, name, description) in enumerate(rows):
        y = 100 + 50 * index
        page.insert_image(pymupdf.Rect(78, y + 13, 102, y + 37), stream=png)
        if name:
            page.insert_text((125, y + 28), name, fontsize=10)
            page.insert_text((285, y + 28), description, fontsize=10)
        cells.append(
            [pymupdf.Rect(a, y, b, y + 50) for a, b in ((60, 120), (120, 280), (280, 540))]
        )
    has_icon = [[True, False, False] for _ in rows]
    table = Table(pymupdf.Rect(60, 100, 540, 100 + 50 * len(rows)), cells, has_icon)
    return replace(analyze_page(page), tables=[table])


def processor(tmp_path, store, describer=None):
    return FigureProcessor(
        config=FigureConfig(enabled=True),
        template="{title} trang {page}\n{callouts}",
        describer=describer or FakeDescriber(),
        store=store,
        output_dir=tmp_path / "processed",
    )


def test_fake_describer_matches_port():
    assert isinstance(FakeDescriber(), ImageDescriber)


def test_find_regions_keeps_vector_figure_and_drops_small_mark(figure_pdf):
    with pymupdf.open(figure_pdf) as pdf:
        regions = regions_of(pdf[0])
        assert regions_of(pdf[1]) == []
    assert len(regions) == 1
    assert regions[0].contains(pymupdf.Point(300, 300))


def test_match_callouts_reads_next_page_and_reports_missing_legend(figure_pdf):
    with pymupdf.open(figure_pdf) as pdf:
        region = regions_of(pdf[0])[0]
        callouts, issues = match_callouts(pdf[0].get_text("words"), read_legend(pdf, 1), region)
    assert [(c.label, c.text) for c in callouts] == [("A", "Synthetic warning light")]
    assert issues == ["label_without_legend:B"]


def test_ingest_keeps_image_and_separates_generated_chunk(tmp_path, figure_pdf, make_document):
    store = fake_store()
    chunker = FixedSizeChunker(figure_processing="test")
    pipeline = IngestionPipeline(store, chunker, figures=processor(tmp_path, store))
    result = pipeline.ingest(figure_pdf, make_document(figure_pdf))

    text_chunks = [c for c in result.chunks if c.chunker == "fixed"]
    figure_chunks = [c for c in result.chunks if c.chunker == FIGURE_CHUNKER]
    assert len(figure_chunks) == 1
    chunk = figure_chunks[0]
    assert chunk.text.startswith(GENERATED_PREFIX)
    assert "fx-manual-vi#fig-001-01" in chunk.text
    assert "A: Synthetic warning light (bên trái)" in chunk.text
    assert chunk.seq == len(text_chunks) and chunk.page_start == 1
    assert not any(GENERATED_PREFIX in c.text for c in text_chunks)

    figure = store.write.call_args.kwargs["figures"][0]
    assert figure.status == "draft"
    assert (tmp_path / "processed" / figure.image_path).stat().st_size > 0


def test_second_ingest_uses_cache_and_produces_identical_chunks(
    tmp_path, figure_pdf, make_document
):
    store, describer = fake_store(), FakeDescriber()
    pipeline = IngestionPipeline(
        store,
        FixedSizeChunker(figure_processing="test"),
        figures=processor(tmp_path, store, describer),
    )
    document = make_document(figure_pdf)
    first = pipeline.ingest(figure_pdf, document)
    second = pipeline.ingest(figure_pdf, document)
    assert len(describer.calls) == 1
    assert first.chunks == second.chunks


def test_unknown_and_missing_labels_are_recorded_not_indexed(tmp_path, figure_pdf, make_document):
    store = fake_store()
    describer = FakeDescriber(positions=(("Z", "tự thêm"),))
    pipeline = IngestionPipeline(
        store,
        FixedSizeChunker(figure_processing="test"),
        figures=processor(tmp_path, store, describer),
    )
    result = pipeline.ingest(figure_pdf, make_document(figure_pdf))
    issues = store.write.call_args.kwargs["figures"][0].callout_issues
    assert {"vlm_unknown_label:Z", "vlm_missing_label:A"} <= set(issues)
    assert "tự thêm" not in result.chunks[-1].text


def test_invalid_vlm_json_stops_ingest(tmp_path, figure_pdf, make_document):
    class BadJson(FakeDescriber):
        def describe_image(self, prompt, png, schema):
            return "không phải json"

    store = fake_store()
    pipeline = IngestionPipeline(
        store,
        FixedSizeChunker(figure_processing="test"),
        figures=processor(tmp_path, store, BadJson()),
    )
    with pytest.raises(IngestionError):
        pipeline.ingest(figure_pdf, make_document(figure_pdf))
    store.write.assert_not_called()


@pytest.mark.parametrize("error", [LLMError("api down"), ValueError("bad json")])
def test_vlm_failure_stops_ingest_before_any_write(tmp_path, figure_pdf, make_document, error):
    store = fake_store()
    pipeline = IngestionPipeline(
        store,
        FixedSizeChunker(figure_processing="test"),
        figures=processor(tmp_path, store, FakeDescriber(error=error)),
    )
    with pytest.raises(IngestionError):
        pipeline.ingest(figure_pdf, make_document(figure_pdf))
    store.write.assert_not_called()


def test_markdown_is_not_sent_to_vlm(tmp_path, markdown_file, make_document):
    store, describer = fake_store(), FakeDescriber()
    pipeline = IngestionPipeline(
        store, FixedSizeChunker(), figures=processor(tmp_path, store, describer)
    )
    result = pipeline.ingest(markdown_file, make_document(markdown_file))
    assert describer.calls == []
    assert all(c.chunker == "fixed" for c in result.chunks)


def _config(tmp_path, enabled):
    path = tmp_path / "config.yaml"
    path.write_text(
        f"ingestion:\n  figures:\n    enabled: {str(enabled).lower()}\n", encoding="utf-8"
    )
    return path


def test_disabled_figures_keep_week_1_chunk_hash(tmp_path):
    settings = Settings(_env_file=None, config_path=_config(tmp_path, False))
    assert make_chunker(settings).config_hash() == WEEK_1_HASH


def test_enabled_figures_hash_changes_with_model(tmp_path):
    path = _config(tmp_path, True)
    first = make_chunker(Settings(_env_file=None, config_path=path, llm_model="a"))
    second = make_chunker(Settings(_env_file=None, config_path=path, llm_model="b"))
    assert WEEK_1_HASH not in (first.config_hash(), second.config_hash())
    assert first.config_hash() != second.config_hash()


def test_description_schema_limits_labels_only_when_present():
    limited = description_schema(["A", "B"])
    item = limited["properties"]["callout_positions"]["items"]
    assert item["properties"]["label"]["enum"] == ["A", "B"]
    plain = description_schema([])
    assert "enum" not in plain["properties"]["callout_positions"]["items"]["properties"]["label"]


def test_vlm_model_overrides_llm_model_only_for_figures(tmp_path):
    path = _config(tmp_path, True)
    with path.open("a", encoding="utf-8") as config:
        config.write("    vlm_model: vision/model\n")
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "figure.v1.md").write_text("{title}", encoding="utf-8")
    settings = Settings(_env_file=None, config_path=path, llm_model="answer/model")
    seen = []

    def make_describer(used):
        seen.append(used.llm_model)
        return FakeDescriber()

    build_ingestion(settings, Mock(spec=DocumentStore), make_describer)
    assert seen == ["vision/model"]
    assert settings.llm_model == "answer/model"


def test_enabled_figures_require_a_model(tmp_path):
    with pytest.raises(ValueError, match="LLM_MODEL"):
        make_chunker(Settings(_env_file=None, config_path=_config(tmp_path, True), llm_model=""))


def test_only_fixed_chunker_is_supported(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("ingestion:\n  chunker: semantic\n", encoding="utf-8")
    with pytest.raises(ValueError, match="chunker"):
        load_ingestion_config(path)


def test_figure_prompt_resolves_next_to_config(tmp_path):
    config = load_ingestion_config(_config(tmp_path, True), "m").figures
    assert config.prompt == tmp_path / "prompts" / "figure.v1.md"


def test_icon_dictionary_names_dedupes_and_drops_unnamed(tmp_path, pdf_file, make_document):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        instances = find_icon_instances(page, icon_table(page), render_dpi=200)
    assert len(instances) == 3  # Hàng không tên bị bỏ

    icons = build_icon_dictionary(instances, make_document(pdf_file), tmp_path)
    assert sorted(i.name_vi for i in icons) == ["Den xi-nhan phai", "Den xi-nhan trai"]
    left = next(i for i in icons if i.name_vi == "Den xi-nhan trai")
    assert left.description_vi == "Nhap nhay ben trai"
    assert len(left.occurrences) == 2  # Hai hàng cùng icon gộp làm một
    assert (tmp_path / left.image_path).stat().st_size > 0


def test_images_inside_table_are_not_figures():
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        layout = icon_table(page)
        assert find_regions(page, layout, FigureConfig(min_size_pt=1)) == []


def test_warning_box_stays_out_of_adjacent_figure(tmp_path):
    path = tmp_path / "box.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        shape = page.new_shape()
        shape.draw_circle((300, 200), 90)
        shape.finish(color=(0, 0, 0))
        for y in (293, 320, 420):  # Hộp một cột, sát ngay dưới hình
            shape.draw_line((100, y), (500, y))
        for x in (100, 500):
            shape.draw_line((x, 293), (x, 420))
        shape.finish(color=(0, 0, 0), width=0.5)
        shape.commit()
        page.insert_text((110, 310), "WARNING")
        page.insert_text((110, 350), "Synthetic warning body")
        pdf.save(path)
    with pymupdf.open(path) as pdf:
        regions = regions_of(pdf[0])
    assert len(regions) == 1
    assert regions[0].y1 < 300


def _icon(name):
    occurrence = IconOccurrence(pdf_page=1, bbox=[0, 0, 1, 1], name_vi=name)
    return Icon(
        icon_id=f"d#{name}",
        doc_id="d",
        phash="0",
        image_path="x.png",
        name_vi=name,
        description_vi="",
        occurrences=[occurrence],
    )


def test_links_keep_left_and_right_apart():
    figure = Figure(
        figure_id="d#fig-001-01",
        doc_id="d",
        pdf_page=1,
        bbox=[0, 0, 1, 1],
        image_path="x.png",
        image_sha256="a" * 64,
        callouts=[
            Callout(label="U", text="Đèn chỉ thị xi-nhan trái"),
            Callout(label="K", text="Đèn chỉ thị xi-nhan phải"),
            Callout(label="L", text="Đèn chỉ thị đèn chiếu xa"),
            Callout(label="Q", text="Tổng quãng đường xe đã đi được"),
        ],
        description=FigureDescription(description_vi="Mô tả"),
        vlm_model="m",
        prompt_version="v",
    )
    icons = link_icons_to_callouts(
        [_icon("Bật đèn xi-nhan trái"), _icon("Chế độ chiếu xa"), _icon("Chế độ chiếu gần")],
        [figure],
    )
    assert [[r.label for r in i.callout_refs] for i in icons] == [["U"], ["L"], []]


def test_distinct_words_keep_direction():
    assert "trái" in _distinct_words("Đèn chỉ thị xi-nhan trái")
