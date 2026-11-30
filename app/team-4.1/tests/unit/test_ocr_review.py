"""Regression evidence from Fadil three-column warnings and PDF numeric text overlays."""

import pytest

pytest.importorskip("scipy")

from PIL import Image, ImageDraw  # noqa: E402

from src.ingestion.ocr.review import column_rules, number_pairs, overlay_native  # noqa: E402


def test_warning_frames_adjacent_to_rules_do_not_merge_three_columns():
    image = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(image)
    for x in [200, 400]:
        draw.line((x, 20, x, 380), fill="#dddddd")
    draw.rectangle((205, 100, 390, 365), fill="#eeeeee", outline="#555555")
    assert column_rules(image) == [0, 200, 400, 600]


def test_a_broad_warning_background_is_not_a_three_column_page():
    image = Image.new("RGB", (600, 400), "white")
    ImageDraw.Draw(image).rectangle((300, 30, 500, 370), fill="#dddddd")
    assert column_rules(image) == []


def test_direct_pdf_number_requires_same_physical_position():
    words = [{"text": "59", "left": "100", "top": "100", "width": "40", "height": "20"}]
    native = [(24, 24, 33, 29, "39", 0, 0, 0), (124, 24, 133, 29, "99", 0, 0, 1)]
    result, log = overlay_native(words, native, [0, 0, 600, 400], 300)
    assert result[0]["text"] == "39"
    assert words[0]["text"] == "59"
    assert log[0]["reason"] == "pdf_native_text_at_same_position"
    unchanged, log = overlay_native(words, native[1:], [0, 0, 600, 400], 300)
    assert unchanged[0]["text"] == "59" and not log


def test_ambiguous_native_layer_cannot_choose_a_value():
    words = [{"text": "59", "left": "100", "top": "100", "width": "40", "height": "20"}]
    native = [(24, 24, 33, 29, "39", 0, 0, 0), (24, 24, 33, 29, "49", 0, 0, 1)]
    result, log = overlay_native(words, native, [0, 0, 600, 400], 300)
    assert result[0]["text"] == "59" and not log


def test_review_does_not_confuse_vietnamese_o_with_an_extra_number():
    assert number_pairs("xe ở tốc độ 15 km/h", "xe 8 tôc d 15 km/h") == []
    assert number_pairs("“CAO” 52°C", "“CAO” 32°C") == [{"primary": "52°C", "alternative": "32°C"}]


from src.ingestion.ocr.review import in_running_head, native_running_head  # noqa: E402


def test_native_running_head_preserves_printed_folio_and_label():
    native = [
        (480, 26, 490, 37, "39"),
        (400, 27, 420, 37, "Bộ"),
        (423, 27, 466, 37, "phận chứa đồ"),
        (50, 50, 100, 60, "Nội dung"),
    ]
    head = native_running_head(native, 532, 385)
    assert head["printed_page"] == 39
    assert head["label"] == "Bộ phận chứa đồ"
    assert in_running_head([480, 27, 490, 36], head)
    assert not in_running_head([50, 50, 100, 60], head)
    assert not in_running_head([480, 27, 490, 50], head)


@pytest.mark.parametrize(
    "native",
    [
        [(250, 26, 260, 37, "39")],
        [(480, 350, 490, 365, "39")],
        [(42, 26, 50, 37, "38"), (480, 26, 490, 37, "39")],
        [],
    ],
)
def test_running_head_leaves_forms_bottom_folios_and_ambiguous_pages_untouched(native):
    assert native_running_head(native, 532, 385) is None
    assert not in_running_head([42, 26, 50, 37], None)
