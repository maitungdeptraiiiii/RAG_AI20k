"""Structural image inventory keeps missing/unlabelled images visible without invented captions."""

import json
from types import SimpleNamespace

import pytest

from scripts import audit_corpus_images as images


def test_inline_pdf_images_get_literal_source_region_instead_of_a_missing_asset():
    import pymupdf

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=120, height=100)
        page.draw_rect(pymupdf.Rect(10, 10, 40, 40), fill=(1, 0, 0))
        data, extension, kind = images.pdf_image_bytes(
            pdf,
            page,
            {
                "xref": 0,
                "bbox": [10, 10, 40, 40],
            },
        )
        assert data.startswith(b"\x89PNG") and extension == "png"
        assert kind == "source_region_render_200dpi"
        with pytest.raises(ValueError, match="bounds"):
            images.pdf_image_bytes(pdf, page, {"xref": 0, "bbox": [200, 200, 210, 210]})


def test_html_audit_distinguishes_caption_context_and_missing(tmp_path, monkeypatch, make_document):
    source = tmp_path / "book.html"
    source.write_text("""<article data-id="100" data-chapter="C" data-title="T">
    <p class="Image"><img id="car" src="https://example/car.png"></p>
    <table><tr><td><img id="badge" src="https://example/badge.png"></td>
    <td>Cổng sạc</td></tr></table>
    <p class="Image"><img id="seat" src="https://example/seat.png"></p>
    <p class="Image"><img id="missing" src="https://example/missing.png"></p>
    </article>""")
    doc = make_document(source, format="html", model_year=None)
    folder = tmp_path / doc.doc_id / "images"
    folder.mkdir(parents=True)
    for name in ("car", "seat", "badge"):
        (folder / f"{name}.png").write_bytes(name.encode())
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "pages.jsonl").write_text(
        json.dumps(
            {
                "doc_id": doc.doc_id,
                "pdf_page": None,
                "section_id": "om-100",
                "section_path": ["<script>do not execute</script>"],
                "source_artifact": "book.html",
                "text": "Ngữ cảnh mục nguồn",
                "excluded_reason": None,
            }
        )
        + "\n"
    )
    monkeypatch.setattr(
        images,
        "load_bundle",
        lambda _: SimpleNamespace(
            manifest={"snapshot_id": "test-corpus", "chunk_config_hash": "deadbeef"},
            documents=[doc],
        ),
    )
    for name in ("figures.py", "om_figures.py"):
        helper = tmp_path / "app/team-4.1/src/ingestion" / name
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text("fixture helper identity")
    output = tmp_path / "out"
    summary = images.audit(tmp_path, bundle, output)
    assert summary["total_image_occurrences"] == 3
    assert summary["html_caption_count"] == 1
    assert summary["caption_kind_counts"] == {
        "source_legend_structural_match": 1,
        "section_context_only": 2,
    }
    rows = [json.loads(line) for line in (output / "images.jsonl").read_text().splitlines()]
    assert rows[0]["caption"].endswith("1. Cổng sạc")
    assert rows[1]["caption"] == "" and rows[1]["image_path"] is not None
    assert rows[2]["image_path"] is None and "local_image_missing" in rows[2]["issues"]
    assert all(not r["facts_eligible"] and not r["content_verified"] for r in rows)
    assert summary["audit_chunk_config_hash"] != "deadbeef"
    assert "<script>do not execute</script>" not in (output / "REVIEW.html").read_text()
    with pytest.raises(ValueError, match="empty output"):
        images.audit(tmp_path, bundle, output)
    source.write_text("changed")
    with pytest.raises(ValueError, match="Source hash drift"):
        images.audit(tmp_path, bundle, tmp_path / "drift")
