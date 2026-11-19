"""Integration boundary of OCR review, physical-page citation and isolated trial export."""

import json

import pytest

from src.domain.documents import Chunk
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.handoff import prepare


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False))


def fixture_lock(root, texts, excluded=None):
    bundle = root / "review"
    bundle.mkdir()
    pdf = root / "source.pdf"
    pdf.write_bytes(b"original PDF bytes")
    digest = sha256(pdf)
    manifest = {"doc_id": "test-manual", "source_sha256": digest, "pages_expected": len(texts)}
    write_json(bundle / "manifest.json", manifest)
    text_hashes, metadata_hashes = {}, {}
    for n, text in enumerate(texts, 1):
        page = bundle / f"pages/pdf-{n:03}"
        page.mkdir(parents=True)
        (page / "text.txt").write_text(text)
        write_json(page / "page.json", {"pdf_page": n, "source_sha256": digest})
        text_hashes[str(n)] = sha256(page / "text.txt")
        metadata_hashes[str(n)] = sha256(page / "page.json")
    entry = {
        "document": {
            "doc_id": "test-manual",
            "title": "Test manual",
            "source_uri": "upload://source.pdf",
            "format": "pdf",
            "doc_type": "manual",
            "model": "Fadil",
            "model_year": None,
            "checksum_sha256": digest,
            "retrieved_at": "2026-11-10T00:00:00Z",
        },
        "source_pdf": "source.pdf",
        "bundle": "review",
        "page_count": len(texts),
        "review_status": "partial_sample_review_only",
        "excluded_pages": excluded or {},
        "printed_pages": {"1": 7},
        "page_text_sha256": text_hashes,
        "page_metadata_sha256": metadata_hashes,
        "pinned_files": {"review/manifest.json": sha256(bundle / "manifest.json")},
    }
    lock = root / "lock.json"
    write_json(lock, {"schema_version": 1, "documents": [entry]})
    return lock


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_trial_preserves_physical_citation_units_table_headers_and_provisional_status(tmp_path):
    table = "[Đầu trang nguồn: Chương | 7]\n\nThông số [mm]\nSố | Mạch\n" + "\n".join(
        f"{n} | Dòng mạch riêng {n}" for n in range(1, 30)
    )
    lock = fixture_lock(tmp_path, [table, "SƠ ĐỒ CHƯA XÁC MINH", ""], {"2": "unverified diagram"})
    output = tmp_path / "trial"
    summary = prepare(tmp_path, lock, output, chunk_size=250)
    chunks = [Chunk.model_validate(c) for c in read_lines(output / "chunks.jsonl")]
    assert len(chunks) > 1
    assert all(c.page_start == c.page_end == 1 and c.model_year is None for c in chunks)
    assert all("Số | Mạch" in c.text and "Đầu trang nguồn" not in c.text for c in chunks)
    assert all("[mm]" in c.text for c in chunks)
    provenance = read_lines(output / "provenance.jsonl")
    assert all(p["evidence_kind"] == "review_transcript" for p in provenance)
    assert all(p["printed_page"] == 7 and p["pdf_page"] == 1 for p in provenance)
    assert all(
        p["facts_eligible"] is False and p["independent_approval"] == "pending" for p in provenance
    )
    assert all(p["review_status"] == "partial_sample_review_only" for p in provenance)
    assert len(read_lines(output / "pages.jsonl")) == 3
    assert summary["num_pages"] == 3 and summary["production_ready"] is False
    assert summary["excluded_pages"][0]["pdf_page"] == 2
    for name, digest in summary["artifacts_sha256"].items():
        assert sha256(output / name) == digest


def test_changed_input_is_rejected_before_output_is_created(tmp_path):
    lock = fixture_lock(tmp_path, ["Dầu 4,0 L"])
    (tmp_path / "review/pages/pdf-001/text.txt").write_text("Dầu 40 L")
    with pytest.raises(ValueError, match="transcript changed"):
        prepare(tmp_path, lock, tmp_path / "trial")
    assert not (tmp_path / "trial").exists()


def test_snapshot_is_deterministic_and_new_review_changes_chunk_identity(tmp_path):
    lock = fixture_lock(tmp_path, ["Dầu 4,0 L"])
    one = prepare(tmp_path, lock, tmp_path / "one")
    two = prepare(tmp_path, lock, tmp_path / "two")
    assert one == two
    assert (tmp_path / "one/chunks.jsonl").read_bytes() == (
        tmp_path / "two/chunks.jsonl"
    ).read_bytes()
    page = tmp_path / "review/pages/pdf-001/text.txt"
    page.write_text("Dầu 5,0 L")
    value = json.loads(lock.read_text())
    value["documents"][0]["page_text_sha256"]["1"] = sha256(page)
    write_json(lock, value)
    three = prepare(tmp_path, lock, tmp_path / "three")
    assert one["chunk_config_hash"] != three["chunk_config_hash"]
    assert one["snapshot_id"] != three["snapshot_id"]


def test_pending_source_warning_stays_with_every_chunk(tmp_path):
    lock = fixture_lock(tmp_path, ["Nội dung gốc. " * 100])
    value = json.loads(lock.read_text())
    value["documents"][0]["page_warnings"] = {"1": ["Khoảng 9 tới 8 kg: nguồn cần xác minh"]}
    write_json(lock, value)
    prepare(tmp_path, lock, tmp_path / "trial", chunk_size=300)
    assert all("CẢNH BÁO NGUỒN" in c["text"] for c in read_lines(tmp_path / "trial/chunks.jsonl"))
    assert all(p["warnings"] for p in read_lines(tmp_path / "trial/provenance.jsonl"))


def test_year_cannot_be_inferred_from_catalog_and_existing_output_is_preserved(tmp_path):
    lock = fixture_lock(tmp_path, ["Nguồn"])
    value = json.loads(lock.read_text())
    value["documents"][0]["document"]["model_year"] = 2019
    write_json(lock, value)
    with pytest.raises(ValueError, match="Unverified model year"):
        prepare(tmp_path, lock, tmp_path / "trial")
    output = tmp_path / "existing"
    output.mkdir()
    (output / "sentinel").write_text("keep")
    with pytest.raises(ValueError, match="new empty"):
        prepare(tmp_path, lock, output)
    assert (output / "sentinel").read_text() == "keep"


@pytest.mark.parametrize(
    "header,row",
    [
        ("| Thông số | Đơn vị | Xe |", "| Giá trị {n} | [mm] | 123 |"),
        ("Thông số\tĐơn vị\tXe", "Giá trị {n}\t[mm]\t123"),
    ],
)
def test_markdown_and_legacy_tsv_headers_repeat_without_losing_units(tmp_path, header, row):
    lock = fixture_lock(tmp_path, [header + "\n" + "\n".join(row.format(n=n) for n in range(20))])
    prepare(tmp_path, lock, tmp_path / "trial", chunk_size=240)
    chunks = read_lines(tmp_path / "trial/chunks.jsonl")
    assert len(chunks) > 1
    assert all(header in c["text"] and "[mm]" in c["text"] for c in chunks)


def test_bm25_smoke_checks_physical_citation_and_detects_tampered_exports(tmp_path):
    from scripts.smoke_ocr_handoff import run

    lock = fixture_lock(tmp_path, ["Dung tích xy lanh 1399 cm³"])
    output = tmp_path / "trial"
    prepare(tmp_path, lock, output)
    cases = tmp_path / "cases.json"
    write_json(
        cases,
        [
            {
                "id": "engine",
                "doc_id": "test-manual",
                "query": "xy lanh 1399",
                "expected_pdf_pages": [1],
            }
        ],
    )
    result = run(output, cases)
    assert result["expected_page_hits"] == 1
    assert result["is_quality_eval"] is False
    hit = result["results"][0]["hits"][0]
    assert hit["pdf_page"] == 1 and hit["printed_page"] == 7
    assert hit["evidence_unit"] == "test-manual@p1"
    (output / "chunks.jsonl").write_text("tampered")
    with pytest.raises(ValueError, match="artifact hash mismatch"):
        run(output, cases)


def test_matching_file_hash_cannot_hide_a_forged_page_citation(tmp_path):
    from scripts.smoke_ocr_handoff import run

    lock = fixture_lock(tmp_path, ["Nguồn"])
    output = tmp_path / "trial"
    prepare(tmp_path, lock, output)
    path = output / "provenance.jsonl"
    rows = read_lines(path)
    rows[0]["pdf_page"] = 99
    path.write_text(json.dumps(rows[0]) + "\n")
    manifest = json.loads((output / "manifest.json").read_text())
    manifest["artifacts_sha256"]["provenance.jsonl"] = sha256(path)
    write_json(output / "manifest.json", manifest)
    cases = tmp_path / "cases.json"
    write_json(cases, [])
    with pytest.raises(ValueError, match="mismatched trial provenance"):
        run(output, cases)


def test_postgres_adapter_validates_trial_before_any_database_access(tmp_path):
    from src.ingestion.ocr.trial_store import load_bundle

    lock = fixture_lock(tmp_path, ["Thông số nguồn"])
    output = tmp_path / "trial"
    prepare(tmp_path, lock, output)
    loaded = load_bundle(output)
    assert len(loaded.documents) == len(loaded.chunks) == len(loaded.provenance) == 1
    path = output / "provenance.jsonl"
    rows = read_lines(path)
    rows[0]["source_sha256"] = "0" * 64
    path.write_text(json.dumps(rows[0]) + "\n")
    manifest = json.loads((output / "manifest.json").read_text())
    manifest["artifacts_sha256"]["provenance.jsonl"] = sha256(path)
    write_json(output / "manifest.json", manifest)
    with pytest.raises(ValueError, match="Unsafe/mismatched provenance"):
        load_bundle(output)


def test_native_html_sections_remain_distinct_in_unified_trial(tmp_path):
    from src.ingestion.ocr.trial_store import load_bundle

    lock = fixture_lock(tmp_path, ["Hướng dẫn một", "Hướng dẫn hai"])
    output = tmp_path / "trial"
    prepare(tmp_path, lock, output)
    docs = read_lines(output / "documents.jsonl")
    docs[0]["format"] = "html"
    chunks = read_lines(output / "chunks.jsonl")
    pages = read_lines(output / "pages.jsonl")
    provenance = read_lines(output / "provenance.jsonl")
    for n, (c, p, proof) in enumerate(zip(chunks, pages, provenance, strict=True), 1):
        section = f"om-{n}"
        unit = f"test-manual@s{section}"
        c.update(page_start=None, page_end=None, section_id=section, section_path=[f"Mục {n}"])
        p.update(pdf_page=None, source_unit=unit, section_id=section)
        proof.update(pdf_page=None, evidence_unit=unit, section_id=section)
    manifest = json.loads((output / "manifest.json").read_text())
    manifest["purpose"] = "isolated_corpus_retrieval_trial"
    for name, values in [
        ("documents.jsonl", docs),
        ("chunks.jsonl", chunks),
        ("pages.jsonl", pages),
        ("provenance.jsonl", provenance),
    ]:
        path = output / name
        path.write_text("".join(json.dumps(v) + "\n" for v in values))
        manifest["artifacts_sha256"][name] = sha256(path)
    write_json(output / "manifest.json", manifest)
    loaded = load_bundle(output)
    assert len(loaded.chunks) == 2
    assert {p["evidence_unit"] for p in loaded.provenance.values()} == {
        "test-manual@som-1",
        "test-manual@som-2",
    }
    pages[1]["source_unit"] = pages[0]["source_unit"]
    path = output / "pages.jsonl"
    path.write_text("".join(json.dumps(v) + "\n" for v in pages))
    manifest["artifacts_sha256"]["pages.jsonl"] = sha256(path)
    write_json(output / "manifest.json", manifest)
    with pytest.raises(ValueError, match="Duplicate/missing source pages"):
        load_bundle(output)


def test_trial_exports_to_existing_eval_snapshot_and_rejects_code_drift(tmp_path):
    from scripts.export_corpus_trial import run
    from src.retrieval.runfile import load_snapshot

    lock = fixture_lock(tmp_path, ["Thông số nguồn", "Hướng dẫn bảo dưỡng"])
    bundle = tmp_path / "trial"
    prepare(tmp_path, lock, bundle)
    result = run(bundle, tmp_path / "eval")
    snapshot = load_snapshot(tmp_path / "eval")
    assert result["readback_verified"] and result["chunks"] == 2
    assert snapshot.chunks[0].page_start == 1
    with pytest.raises(ValueError, match="empty output"):
        run(bundle, tmp_path / "eval")
    manifest = json.loads((bundle / "manifest.json").read_text())
    manifest["chunking"]["review_identity"] = "changed"
    write_json(bundle / "manifest.json", manifest)
    with pytest.raises(ValueError, match="drifted"):
        run(bundle, tmp_path / "drift")


def test_corpus_keeps_all_markdown_subsections_under_their_source_citation(tmp_path, monkeypatch):
    from scripts import prepare_corpus_trial as builder
    from src.domain.documents import Document
    from src.ingestion.ocr.trial_store import load_bundle

    lock = fixture_lock(tmp_path, ["Nguồn OCR"])
    ocr = tmp_path / "ocr"
    prepare(tmp_path, lock, ocr)
    source = tmp_path / "policy.md"
    source.write_text("# Bảo hành\n\n## Pin\nBảo hành pin.\n\n## Sơn\nBảo hành sơn.")
    doc = Document.model_validate(
        {
            "doc_id": "test-policy",
            "title": "Bảo hành",
            "source_uri": "https://vinfastauto.com/vn_vi/test",
            "format": "markdown",
            "doc_type": "warranty_policy",
            "checksum_sha256": sha256(source),
            "retrieved_at": "2026-11-17T00:00:00Z",
        }
    )
    monkeypatch.setattr(builder, "select_inputs", lambda *_: ([(source, doc, lock)], []))
    # Synthetic repository has no parser files; only those identity hashes are mocked.
    monkeypatch.setattr(builder, "sha256", lambda p: sha256(p) if p.is_file() else "0" * 64)
    output = tmp_path / "combined"
    builder.build(tmp_path, ocr, output)
    loaded = load_bundle(output)
    pages = [p for p in read_lines(output / "pages.jsonl") if p["doc_id"] == doc.doc_id]
    assert len(pages) == 1
    assert "Bảo hành pin." in pages[0]["text"] and "Bảo hành sơn." in pages[0]["text"]
    chunks = [c for c in loaded.chunks if c.doc_id == doc.doc_id]
    assert "Bảo hành pin." in "\n".join(c.text for c in chunks)
    assert "Bảo hành sơn." in "\n".join(c.text for c in chunks)
    assert {next(iter(c.evidence_units())) for c in chunks} == {pages[0]["source_unit"]}


def test_handoff_archive_is_reproducible_and_usable_without_original_ocr(tmp_path):
    from zipfile import ZipFile

    from scripts.export_corpus_trial import run
    from scripts.package_corpus_trial import package
    from src.ingestion.ocr.trial_store import load_bundle
    from src.retrieval.runfile import load_snapshot

    lock = fixture_lock(tmp_path, ["Nguồn đã chốt"])
    bundle = tmp_path / "trial"
    prepare(tmp_path, lock, bundle)
    snapshot = tmp_path / "eval"
    run(bundle, snapshot)
    (bundle / ".env").write_text("must never be packaged")
    first = package(bundle, snapshot, tmp_path / "first.zip")
    second = package(bundle, snapshot, tmp_path / "second.zip")
    assert first["archive_sha256"] == second["archive_sha256"]
    restored = tmp_path / "restored"
    with ZipFile(tmp_path / "first.zip") as archive:
        assert all(not name.endswith(".env") for name in archive.namelist())
        archive.extractall(restored)
    assert load_bundle(restored / "bundle").chunks == load_snapshot(restored / "retrieval").chunks
    with pytest.raises(ValueError, match="overwrite"):
        package(bundle, snapshot, tmp_path / "first.zip")
