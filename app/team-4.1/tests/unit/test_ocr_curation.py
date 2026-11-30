"""The reviewed transcript must win over raw OCR, with replayable source-bound edits."""

import json

import pytest

from scripts.curate_ocr_transcripts import curate
from src.ingestion.ocr.contract import sha256


def fixture(tmp_path):
    source = tmp_path / "source.pdf"
    source.write_bytes(b"fixed source identity")
    baseline = tmp_path / "baseline"
    page = baseline / "pages/pdf-001"
    page.mkdir(parents=True)
    digest = sha256(source)
    (baseline / "manifest.json").write_text(
        json.dumps({"source_sha256": digest, "pages_expected": 1})
    )
    (page / "text.txt").write_text("WRONG RAW VALUE 1000")
    (page / "reviewed.txt").write_text("Dung tích 5 L")
    (page / "page.json").write_text(json.dumps({"source_sha256": digest, "pdf_page": 1}))
    transcripts = tmp_path / "review"
    transcripts.mkdir()
    final = transcripts / "pdf-001.txt"
    final.write_text("Dung tích 5 [L]")
    (transcripts / "corrections.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "doc_id": "test-manual",
                "source_sha256": digest,
                "replacements": [
                    {
                        "pdf_page": 1,
                        "old": "5 L",
                        "new": "5 [L]",
                        "expected_count": 1,
                        "reason": "Source unit transcription",
                    }
                ],
            }
        )
    )
    (transcripts / "review-log.json").write_text(
        json.dumps(
            [
                {
                    "pdf_page": 1,
                    "source_sha256": digest,
                    "before_text_sha256": sha256(page / "reviewed.txt"),
                    "after_text_sha256": sha256(final),
                    "review_status": "assistant_source_pass_pending_independent_review",
                }
            ]
        )
    )
    return source, baseline, transcripts


def test_curation_uses_reviewed_text_and_keeps_raw_lineage(tmp_path):
    source, baseline, transcripts = fixture(tmp_path)
    output = tmp_path / "out"
    manifest = curate(source, baseline, transcripts, output)
    assert (output / "pages/pdf-001/text.txt").read_text() == "Dung tích 5 [L]"
    proof = json.loads((output / "pages/pdf-001/page.json").read_text())
    assert proof["raw_ocr_text_sha256"] == sha256(baseline / "pages/pdf-001/text.txt")
    assert proof["independent_approval"] == "pending" and proof["facts_eligible"] is False
    assert manifest["baseline_text_filename"] == "reviewed.txt"
    assert "#page=1" in (output / "REVIEW.html").read_text()
    with pytest.raises(ValueError, match="empty output"):
        curate(source, baseline, transcripts, output)


@pytest.mark.parametrize("change", ["source", "transcript", "baseline", "extra_page", "log"])
def test_curation_refuses_drift_before_writing(tmp_path, change):
    source, baseline, transcripts = fixture(tmp_path)
    if change == "source":
        source.write_bytes(b"different source")
    elif change == "transcript":
        (transcripts / "pdf-001.txt").write_text("Dung tích 50 [L]")
    elif change == "baseline":
        (baseline / "pages/pdf-001/reviewed.txt").write_text("Unreviewed replacement")
    elif change == "extra_page":
        (transcripts / "pdf-002.txt").write_text("unexpected")
    else:
        (transcripts / "review-log.json").write_text("[]")
    output = tmp_path / "out"
    with pytest.raises(ValueError):
        curate(source, baseline, transcripts, output)
    assert not output.exists()
