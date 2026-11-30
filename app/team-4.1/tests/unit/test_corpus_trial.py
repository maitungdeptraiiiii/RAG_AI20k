"""Corpus scope must reject unsafe inputs without fetching or guessing validity."""

import hashlib
import json
from types import SimpleNamespace

from scripts.prepare_corpus_trial import select_inputs


def test_scope_deduplicates_across_manifests_and_holds_out_sales(tmp_path):
    data = tmp_path / "data/team-4.1"
    manifests = data / "manifest"
    manifests.mkdir(parents=True)
    raw = data / "raw"
    raw.mkdir()

    def entry(name, content=b"manual", **updates):
        (raw / f"{name}.md").write_bytes(content)
        return {
            "doc_id": name,
            "title": name,
            "source_uri": "https://vinfastauto.com/vn_vi/test",
            "format": "markdown",
            "doc_type": "service_policy",
            "checksum_sha256": hashlib.sha256(content).hexdigest(),
            "retrieved_at": "2026-11-17T00:00:00Z",
        } | updates

    payloads = {
        "a-manual.yaml": [entry("original")],
        "manuals.yaml": [entry("duplicate")],
        "warranty_books.yaml": [],
        "shared-policies.yaml": [
            entry("bus", content=b"bus", model="EB 6", vehicle_group="E-BUS"),
            entry("changed", checksum_sha256="0" * 64),
            entry("missing", content=b"missing"),
        ],
        "sales_policies.yaml": [entry("sale", doc_type="sales_policy")],
        "vinfastvn.yaml": [],
        "brochures.yaml": [],
    }
    (raw / "missing.md").unlink()
    for name, sources in payloads.items():
        (manifests / name).write_text(json.dumps({"sources": sources}))
    selected, decisions = select_inputs(tmp_path, SimpleNamespace(documents=[]))
    assert [doc.doc_id for _, doc, _ in selected] == ["original"]
    statuses = {d["doc_id"]: d["status"] for d in decisions}
    assert statuses == {
        "original": "selected",
        "duplicate": "duplicate",
        "bus": "excluded_non_car",
        "changed": "checksum_mismatch",
        "missing": "missing_file",
        "sale": "held_out",
    }
