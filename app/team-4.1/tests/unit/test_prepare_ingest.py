import hashlib
import json

import pytest
import yaml

from scripts.prepare_ingest import inspect_document, prepare, rebuild_profiles
from scripts.scape.common.paths import source_path
from scripts.scape.inputs import load_local_inputs
from src.core.config import IngestionConfig
from src.domain.sources import is_vinfast_url
from src.storage.repositories.tool_data import official_uri


@pytest.mark.parametrize(
    "uri,expected",
    [
        ("https://static-cms-prod.vinfastauto.com/a.pdf", True),
        ("https://om.vinfastauto.com/book", True),
        ("https://storage.googleapis.com/vinfast-data-01/brochure/book.pdf", True),
        ("https://storage.googleapis.com/other-bucket/book.pdf", False),
        ("https://vinfastauto.com.evil.test/book.pdf", False),
        ("https://user:secret@vinfastauto.com/book.pdf", False),
    ],
)
def test_collector_preparation_and_fact_import_share_source_policy(uri, expected):
    assert is_vinfast_url(uri) is expected
    assert official_uri(uri) is expected


def test_fact_import_also_accepts_vinfastvn_for_prices_and_specs():
    # Team chấp nhận vinfastvn.vn cho bảng giá/thông số; collector vẫn coi là nguồn phân phối.
    uri = "https://vinfastvn.vn/vinfast-vf-3/"
    assert is_vinfast_url(uri) is False
    assert official_uri(uri) is True


@pytest.mark.parametrize(
    ("uri", "expected"),
    [
        ("https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/3/44397/51-nd-cp.pdf", True),
        ("https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/01/155-btc.signed.pdf", True),
        ("https://sxd.quangngai.gov.vn/tin-tuc.html", True),
        ("https://chinhphu.vn.evil.test/doc.pdf", False),
        ("https://notchinhphu.vn/doc.pdf", False),
        ("http://congbaocdn.chinhphu.vn/doc.pdf", False),
        ("https://vinfastvn.vn/vinfast-vf-3/", False),
    ],
)
def test_fee_rules_accept_government_portal_sources(uri, expected):
    assert official_uri(uri, government=True) is expected


def test_profiles_keep_acquisition_time_and_hash_the_actual_markdown(tmp_path):
    root = tmp_path
    raw = root / "raw/vinfastvn/vinfastvn-vinfast-vf-3.html"
    raw.parent.mkdir(parents=True)
    content = (
        '<title>VF 3</title><div class="the-content-box" id="tong_quan"><p>Xe đô thị</p></div>'
    )
    raw.write_text(content)
    saved = root / "processed/vinfastvn/vinfast-vf-3/sections.json"
    saved.parent.mkdir(parents=True)
    acquired = "2026-11-06T12:00:00+07:00"
    saved.write_text(
        json.dumps(
            {
                "source_uri": "https://vinfastvn.vn/vinfast-vf-3/",
                "checksum_sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
                "retrieved_at": acquired,
            }
        )
    )
    results = rebuild_profiles(root, root / "processed/legacy/test")
    assert results[0]["status"] == "prepared"
    manifest = root / "manifest/vinfastvn.yaml"
    path, doc = load_local_inputs(manifest, root)[0]
    assert path == saved.with_suffix(".md")
    assert doc.doc_type == "vehicle_profile"
    assert doc.retrieved_at.isoformat() == acquired
    assert doc.checksum_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert doc.checksum_sha256 != results[0]["raw_sha256"]
    assert list((root / "processed/legacy/test").rglob("sections.json"))
    second = rebuild_profiles(root, root / "processed/legacy/second")
    assert second[0]["markdown_sha256"] == results[0]["markdown_sha256"]
    assert not (root / "processed/legacy/second").exists()


def test_profile_rebuild_does_not_invent_acquisition_metadata(tmp_path):
    raw = tmp_path / "raw/vinfastvn/vinfastvn-vinfast-vf-3.html"
    raw.parent.mkdir(parents=True)
    raw.write_text("<title>VF 3</title>")
    rows = rebuild_profiles(tmp_path, tmp_path / "backup")
    assert rows[0]["status"] == "error"
    assert "provenance" in rows[0]["error"]
    assert not (tmp_path / "manifest/vinfastvn.yaml").exists()


def test_preflight_does_not_call_parser_for_a_checksum_mismatch(
    tmp_path, markdown_file, make_document, monkeypatch
):
    doc = make_document(markdown_file)
    path = source_path(tmp_path / "raw", doc)
    path.parent.mkdir(parents=True)
    path.write_text("changed content")
    monkeypatch.setattr(
        "scripts.prepare_ingest.MarkdownParser",
        lambda: pytest.fail("Do not parse a tampered artifact"),
    )
    row, _ = inspect_document(doc, tmp_path, "manuals", IngestionConfig())
    assert row["status"] == "checksum_mismatch"
    assert not row["technical_ready"]


def test_preflight_reports_a_missing_file_without_using_catalog_download_status(
    tmp_path, markdown_file, make_document
):
    doc = make_document(markdown_file)
    row, _ = inspect_document(doc, tmp_path, "manuals", IngestionConfig())
    assert row["metadata_complete"]
    assert row["status"] == "missing_file"


def test_valid_pdf_without_text_is_held_for_ocr(tmp_path, make_document):
    from pypdf import PdfWriter

    source = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    with source.open("wb") as stream:
        writer.write(stream)
    doc = make_document(source, source_uri="https://static-cms-prod.vinfastauto.com/scan.pdf")
    target = source_path(tmp_path / "raw", doc)
    target.parent.mkdir(parents=True)
    target.write_bytes(source.read_bytes())
    row, _ = inspect_document(doc, tmp_path, "manuals", IngestionConfig())
    assert row["file_exists"] and row["metadata_complete"]
    assert row["status"] == "needs_ocr"
    assert not row["technical_ready"] and not row["customer_ingest_ready"]


@pytest.mark.parametrize("manual_error", [None, "legacy", "structured"])
def test_unified_manifest_excludes_secondary_and_rescue_sources(
    tmp_path, markdown_file, make_document, manual_error
):
    root = tmp_path
    manifests = root / "manifest"
    manifests.mkdir()
    config = root / "base.yaml"
    config.write_text("ingestion:\n  chunker: structured\n  figures:\n    enabled: false\n")
    (manifests / "vehicles.yaml").write_text(
        "vehicles:\n  - model: VF 8\n    group: SUV\n    aliases: [VF8]\n"
    )
    from scripts.prepare_ingest import CATALOGS

    for name in CATALOGS.values():
        (manifests / name).write_text("sources: []\n")
    docs = [
        ("manuals.yaml", "ready-manual", "manual", "https://om.vinfastauto.com/book"),
        (
            "vinfastvn.yaml",
            "vinfastvn-vinfast-vf-3",
            "vehicle_profile",
            "https://vinfastvn.vn/vinfast-vf-3/",
        ),
        (
            "sources.yaml",
            "vf3-emergency-response",
            "manual",
            "https://static-cms-prod.vinfastauto.com/rescue.pdf",
        ),
    ]
    for name, identity, kind, uri in docs:
        payload = markdown_file.read_text() + "\n" + identity
        source = root / f"{identity}.md"
        source.write_text(payload)
        doc = make_document(source, doc_id=identity, doc_type=kind, source_uri=uri, model="VF8")
        target = source_path(root / "raw", doc)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        (manifests / name).write_text(yaml.safe_dump({"sources": [doc.model_dump(mode="json")]}))
    if manual_error:
        collection = {
            "doc_id": "ready-manual",
            "status": "error",
            "error": "Manual content changed; register a new document version",
        }
        if manual_error == "structured":
            collection.update(
                error="Rendered Markdown checksum differs",
                error_code="artifact_checksum_mismatch",
                candidate_path="processed/manuals/review/candidate.md",
            )
        (manifests / "manual_survey.yaml").write_text(
            yaml.safe_dump({"manuals": [{"collection": collection}]})
        )
    report = prepare(root, root / "processed/ingest_ready", config, rebuild=False)
    ready = load_local_inputs(root / "processed/ingest_ready/documents.yaml", root)
    assert [doc.doc_id for _, doc in ready] == ([] if manual_error else ["ready-manual"])
    if not manual_error:
        assert ready[0][1].model == "VF 8"
        assert ready[0][1].vehicle_group == "SUV"
    assert report["database_writes"] == report["llm_calls"] == 0
    assert report["customer_documents_ready"] == (0 if manual_error else 1)
    assert len(report["documents"]) == 3
    assert all(row["technical_ready"] for row in report["documents"])
    review = load_local_inputs(root / "processed/ingest_ready/review_candidates.yaml", root)
    expected = {"vinfastvn-vinfast-vf-3", "vf3-emergency-response"}
    if manual_error:
        expected.add("ready-manual")
        row = next(row for row in report["documents"] if row["doc_id"] == "ready-manual")
        assert row["status"] == "artifact_checksum_mismatch"
        assert "artifact_review_required" in row["customer_corpus_exclusions"]
    assert {doc.doc_id for _, doc in review} == expected
