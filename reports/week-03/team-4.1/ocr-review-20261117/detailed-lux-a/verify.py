"""Recheck every saved Lux A transcript against its selected baseline and correction log."""

import json
from pathlib import Path

from src.ingestion.ocr.contract import apply_corrections, load_corrections, sha256


def verify(root):
    report = Path(__file__).resolve().parent
    source = root / "data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf"
    baseline = (
        root / "data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/review-ready"
    )
    bundle = (
        root / "data/team-4.1/processed/ocr/lux-a2-0-2019-f7c8429f/source-review-v2"
    )
    digest = sha256(source)
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert digest == manifest["source_sha256"]
    assert (
        sha256(root / "app/team-4.1/scripts/curate_ocr_transcripts.py")
        == manifest["curation_code_sha256"]
    )
    rows = load_corrections(
        report / "corrections.json", "lux-a2-0-2019-f7c8429f", digest, 108
    )
    logs = json.loads((report / "review-log.json").read_text())
    assert sorted(r["pdf_page"] for r in logs) == list(range(1, 109))
    for log in logs:
        n = log["pdf_page"]
        original = baseline / f"pages/pdf-{n:03}/reviewed.txt"
        transcript = report / f"pdf-{n:03}.txt"
        replay, _ = apply_corrections(original.read_text(), rows, n)
        assert replay == transcript.read_text(), n
        assert log["before_text_sha256"] == sha256(original), n
        assert log["after_text_sha256"] == sha256(transcript), n
        assert (
            transcript.read_bytes()
            == (bundle / f"pages/pdf-{n:03}/text.txt").read_bytes()
        ), n
        assert log["source_sha256"] == digest and log["facts_eligible"] is False, n
    # Regression checks for missing/cross-column fragments and critical table alignment.
    required = {
        6: ["11\tCòi", "5. Cần gạt mở nắp ca pô"],
        25: ["9 kg tới 18 kg", "E1 04 301 133", "E2 04 10 450"],
        33: ["Đổ vào bình chứa tối thiểu: 1 lít."],
        38: ["màn hình hiển thị.\n1. “Thông tin xe”"],
        58: ["lệ 60:40."],
        70: ["Mở\n1. Nhấn vào cạnh sau", "2. Xoay nắp nhiên liệu ngược chiều"],
        72: ["2,7 / 270 | 3,1 / 310", "2,6 / 260 | [trống]"],
        76: ["2. Ấn tay nhả và mở nắp ca pô."],
        80: ["Bugi\t○\t○\t●", "56.000 km hoặc 36 tháng"],
        81: ["Lọc gió điều hòa\t○\t●\t○", "Dầu phanh\tThay thế sau mỗi 24 tháng"],
        86: [
            "Cổng/chân hỗ trợ khởi động",
            "Thải loại ắc quy cũ",
            "Không tự thay thế cầu chì",
        ],
        94: [
            "130/4.500",
            "300/1.500",
            "4.973x1.900x1.500",
            "Offset[mm] | 30 | 33 | 44",
        ],
        95: ["S5B1ALRVN*", "S5B2ALRVN**", "11,11", "8,32"],
    }
    for n, fragments in required.items():
        text = (report / f"pdf-{n:03}.txt").read_text()
        assert all(fragment in text for fragment in fragments), n
    assert not (report / "pdf-108.txt").read_text().strip()
    return {
        "source_sha256": digest,
        "pages_with_review_records": len(logs),
        "replayed_page_scoped_edits": len(rows),
        "transcript_replay_and_hashes_verified": True,
        "regression_pages": sorted(required),
        "unverified_diagram_pdf_page": 107,
        "independent_approval": "pending",
        "facts_eligible": False,
        "not_character_accuracy_measurement": True,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            verify(Path(__file__).resolve().parents[5]), ensure_ascii=False, indent=2
        )
    )
