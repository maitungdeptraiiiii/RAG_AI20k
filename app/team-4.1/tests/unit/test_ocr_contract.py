"""Prevent source correction leakage and false resume after interrupted OCR writes."""

import json

import pytest

from scripts.ocr_pdf import parse_pages
from src.ingestion.ocr.contract import (
    apply_corrections,
    atomic_json,
    checkpoint_valid,
    load_corrections,
    part_boxes,
    sha256,
)


def test_corrections_are_bound_to_document_and_source_bytes(tmp_path):
    path = tmp_path / "edits.json"
    atomic_json(
        path,
        {
            "schema_version": 1,
            "doc_id": "lux-a",
            "source_sha256": "aaa",
            "replacements": [
                {
                    "pdf_page": 1,
                    "old": "52 C",
                    "new": "32 C",
                    "expected_count": 1,
                    "reason": "image reviewed",
                }
            ],
        },
    )
    for doc_id, checksum in [("lux-sa", "aaa"), ("lux-a", "bbb")]:
        with pytest.raises(ValueError, match="differs"):
            load_corrections(path, doc_id, checksum, 2)
    rows = load_corrections(path, "lux-a", "aaa", 2)
    assert apply_corrections("52 C", rows, 2) == ("52 C", [])
    assert apply_corrections("52 C", rows, 1)[0] == "32 C"
    with pytest.raises(ValueError, match="expected"):
        apply_corrections("52 C and 52 C", rows, 1)
    assert load_corrections(None, "fadil", "bbb", 214) == []


def test_legacy_book_specific_corrections_cannot_silently_load(tmp_path):
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps({"source_sha256": "aaa", "whole_pages": [], "replacements": []}))
    with pytest.raises(ValueError, match="schema_version"):
        load_corrections(path, "fadil", "aaa", 214)


def test_resume_checks_artifact_content_and_preserves_user_notes(tmp_path):
    names = ["text.txt", "raw.txt", "source.png", "READY.md"]
    for name in names:
        (tmp_path / name).write_text("output: " + name)
    atomic_json(
        tmp_path / "page.json",
        {
            "run_identity": "a",
            "pdf_page": 3,
            "artifact_sha256": {n: sha256(tmp_path / n) for n in names},
        },
    )
    assert checkpoint_valid(tmp_path, "a", 3)
    assert not checkpoint_valid(tmp_path, "b", 3)
    assert not checkpoint_valid(tmp_path, "a", 4)
    (tmp_path / "READY.md").write_text("User notes")
    assert checkpoint_valid(tmp_path, "a", 3)
    (tmp_path / "text.txt").write_text("truncated by interruption")
    assert not checkpoint_valid(tmp_path, "a", 3)


def test_checkpoint_rejects_artifact_outside_its_directory(tmp_path):
    folder = tmp_path / "bundle"
    folder.mkdir()
    outside = tmp_path / "other.txt"
    outside.write_text("data")
    names = ["text.txt", "raw.txt", "source.png", "READY.md"]
    for name in names:
        (folder / name).write_text("data")
    hashes = {n: sha256(folder / n) for n in names}
    hashes["../other.txt"] = sha256(outside)
    atomic_json(
        folder / "page.json", {"run_identity": "a", "pdf_page": 1, "artifact_sha256": hashes}
    )
    assert not checkpoint_valid(folder, "a", 1)


def test_auto_geometry_distinguishes_single_pages_and_spreads():
    assert part_boxes(532, 385, "auto", 2, [0, 0, 1, 1]) == [("single", [0, 0, 532, 385])]
    assert part_boxes(1032, 368, "auto", 2, [0, 0, 1, 1]) == [
        ("left", [0, 0, 516, 368]),
        ("right", [516, 0, 1032, 368]),
    ]
    assert len(part_boxes(1032, 368, "single", 2, [0, 0, 1, 1])) == 1


@pytest.mark.parametrize("value", ["0", "1-4", "3-2", "2-99", "a", "1-2-3", ""])
def test_invalid_page_selection_is_rejected(value):
    with pytest.raises(ValueError):
        parse_pages(value, 3)


def test_page_selection_allows_sample_then_full_run():
    assert parse_pages("1-2,2,4", 4) == [1, 2, 4]
    assert parse_pages(None, 4) == [1, 2, 3, 4]


def test_fadil_three_columns_are_not_interleaved():
    pytest.importorskip("scipy")
    from PIL import Image, ImageDraw

    from src.ingestion.ocr.geometry import format_columns, ruled_column_boundaries

    image = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.line((200, 30, 200, 370), fill="#dddddd")
    draw.line((400, 30, 400, 370), fill="#dddddd")
    edges = ruled_column_boundaries(image)
    assert edges == [0, 200, 400, 600]
    lines = [
        {"text": text, "bbox_pixels": box}
        for text, box in [
            ("left first", [20, 40, 180, 60]),
            ("middle first", [220, 40, 380, 60]),
            ("right first", [420, 40, 580, 60]),
            ("left second", [20, 90, 180, 110]),
        ]
    ]
    text, _ = format_columns(lines, [], edges, [0, 0, 600, 400], 300)
    assert text.index("left second") < text.index("middle first") < text.index("right first")


def test_short_illustration_edges_do_not_become_column_separators():
    pytest.importorskip("scipy")
    from PIL import Image, ImageDraw

    from src.ingestion.ocr.geometry import ruled_column_boundaries

    image = Image.new("RGB", (600, 400), "white")
    ImageDraw.Draw(image).line((200, 100, 200, 180), fill="black")
    assert ruled_column_boundaries(image) == []


def test_warning_background_is_not_a_column_rule():
    pytest.importorskip("scipy")
    from PIL import Image, ImageDraw

    from src.ingestion.ocr.geometry import ruled_column_boundaries

    image = Image.new("RGB", (600, 400), "white")
    ImageDraw.Draw(image).rectangle((330, 20, 450, 380), fill="#dddddd")
    assert ruled_column_boundaries(image) == []


def test_spacing_repair_preserves_primary_letters_accents_and_numbers():
    pytest.importorskip("scipy")
    from src.ingestion.ocr.geometry import recover_word_spacing

    assert recover_word_spacing("láixe,nếukhông", "lái xe, nêu không") == "lái xe, nếu không"
    assert recover_word_spacing("245/45R18", "245/45 R18") == "245/45 R18"
    assert recover_word_spacing("32°C ở ghế", "52°C 8 ghê") == "32°C ở ghế"
    assert recover_word_spacing("1.997", "1,997") == "1.997"
    assert recover_word_spacing("100", "10 0") == "100"
    assert recover_word_spacing("1.997", "1. 997") == "1.997"
