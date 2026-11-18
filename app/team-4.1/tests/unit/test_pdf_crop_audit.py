"""Scanned PDF export reuses the cutter without promoting inferred legends."""

import json
from types import SimpleNamespace

import pytest

from scripts import audit_pdf_captions as audit
from src.domain.figures import Callout, Figure, FigureDescription


@pytest.mark.parametrize("ocr_only", [False, True])
def test_source_modes_and_caption_isolation(tmp_path, monkeypatch, make_document, ocr_only):
    source = tmp_path / "source.pdf"
    source.write_bytes(b"source identity fixture")
    doc = make_document(source, format="pdf")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "pages.jsonl").write_text(
        json.dumps(
            {
                "doc_id": doc.doc_id,
                "pdf_page": 1,
                "printed_page": 3,
                "text": "Reviewed source text",
                "source_pdf": "source.pdf",
            }
        )
        + "\n"
    )
    monkeypatch.setattr(
        audit,
        "load_bundle",
        lambda _: SimpleNamespace(documents=[doc], manifest={"snapshot_id": "fixture"}),
    )
    for name in ("figures.py", "pdf_layout.py", "icons.py"):
        path = tmp_path / "app/team-4.1/src/ingestion" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")

    class Cutter:
        def __init__(self, config, template, describer, store, output):
            assert describer is None and store is None
            self.output = output

        def process(self, path, document, **kwargs):
            assert kwargs["describe"] is False
            assert kwargs["parsed"].pages[0].page_label == "3"
            image = self.output / "crop.png"
            image.write_bytes(b"crop fixture")
            return (
                [
                    Figure(
                        figure_id="fixture",
                        doc_id=doc.doc_id,
                        pdf_page=1,
                        bbox=[0, 0, 10, 10],
                        image_path="crop.png",
                        image_sha256=audit.sha256(image),
                        description=FigureDescription(description_vi=""),
                        vlm_model="none",
                        prompt_version="none",
                        chunk_id="unverified",
                        callouts=[Callout(label="1", text="Unverified legend")],
                    )
                ],
                [],
                [],
            )

    monkeypatch.setattr(audit, "FigureProcessor", Cutter)
    output = tmp_path / "output"
    report = audit.run(tmp_path, bundle, output, ocr_only=ocr_only)
    assert report["ocr_pdf_documents"] == int(ocr_only)
    assert report["figure_regions"] == int(ocr_only)
    assert (output / "caption-chunks.jsonl").read_text() == ""
    if ocr_only:
        figure = json.loads((output / "figures.jsonl").read_text())
        assert figure["chunk_id"] is None and figure["callouts"] == []
    with pytest.raises(ValueError, match="empty output"):
        audit.run(tmp_path, bundle, output, ocr_only=ocr_only)
