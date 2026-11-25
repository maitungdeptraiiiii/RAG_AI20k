import json
from pathlib import Path

import pytest

from rag.quality.pii_eval import aggregate, load_dataset, metrics, score_sample


def test_partial_overlap_is_not_full_masking_coverage():
    gold = [(2, 10, "name")]
    assert score_sample(gold, [(2, 6, "name")])["covered"] == 0
    assert score_sample(gold, [(2, 6, "name"), (6, 10, "name")])["covered"] == 1


def test_exact_type_and_boundary_metrics_differ_from_coverage():
    counts = score_sample([(2, 10, "name")], [(1, 11, "address")], [(12, 15)])
    assert counts == {"tp": 0, "fp": 1, "fn": 1, "covered": 1, "gold": 1,
                      "protected": 1, "protected_masked": 0}
    assert metrics(counts)["f1"] == 0 and metrics(counts)["coverage"] == 1


def test_empty_gold_is_not_reported_as_perfect_recall():
    assert metrics(score_sample([], []))["recall"] is None
    assert metrics(score_sample([], []))["f1"] is None


def test_per_type_metrics_and_report_do_not_copy_private_text():
    row = {"id": "s1", "text": "SECRET", "entities": [{"start": 0, "end": 6, "kind": "name"}]}
    report = aggregate([(row, [])])
    assert report["per_type"]["name"]["fn"] == 1
    assert report["documents_with_errors"] == 1
    assert "SECRET" not in json.dumps(report)


def test_duplicate_document_across_splits_is_rejected(tmp_path):
    rows = [{"id": str(i), "group": "same-doc", "split": split, "text": "abc", "entities": []}
            for i, split in enumerate(["dev", "test"])]
    path = tmp_path / "bad.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    with pytest.raises(ValueError, match="crosses"):
        load_dataset(path)


def test_checked_in_synthetic_data_is_valid_but_not_expert_reviewed():
    root = Path(__file__).resolve().parents[3]
    rows = load_dataset(root / "evals/team-4.2/datasets/pii_synthetic_v1.jsonl")
    assert len(rows) == 1000
    assert sum(r["split"] == "test" for r in rows) == 300
    assert all(r["reviewed"] is False for r in rows)


def test_challenge_fixture_preserves_vietnamese_unicode():
    root = Path(__file__).resolve().parents[3]
    rows = load_dataset(root / "evals/team-4.2/datasets/pii_challenge_v1.jsonl")
    assert len(rows) == 28 and "Nguyễn Văn An" in rows[0]["text"]
    assert "Nguy?n" not in rows[0]["text"]
