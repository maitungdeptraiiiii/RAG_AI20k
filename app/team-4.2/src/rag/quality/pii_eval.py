"""Deterministic span and removal metrics, independent of detector predictions."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from rag.quality.pii_detection import KINDS


def load_dataset(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids, groups = set(), {}
    for row in rows:
        if row["id"] in ids or row["split"] not in {"dev", "test"}:
            raise ValueError("Duplicate ID or invalid split")
        ids.add(row["id"])
        if groups.setdefault(row["group"], row["split"]) != row["split"]:
            raise ValueError("Document/template group crosses dev/test")
        text = row["text"]
        gold = [(s["start"], s["end"], s["kind"]) for s in row["entities"]]
        if len(gold) != len(set(gold)):
            raise ValueError("Duplicate gold entity")
        for a, b, kind in gold:
            if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(text) or kind not in KINDS:
                raise ValueError("Invalid gold entity")
        for a, b in row.get("protected", []):
            if not 0 <= a < b <= len(text) or any(a < y and b > x for x, y, _ in gold):
                raise ValueError("Protected fact overlaps PII or has invalid offset")
    return rows


def score_sample(gold, predicted, protected=()):
    gold, predicted = set(map(tuple, gold)), set(map(tuple, predicted))
    # Coverage checks the union of all removed intervals, not just any overlap.
    intervals = sorted((a, b) for a, b, _ in predicted)
    covered = 0
    for a, b, _ in gold:
        cursor = a
        for x, y in intervals:
            if x <= cursor < y:
                cursor = y
        covered += cursor >= b
    return {"tp": len(gold & predicted), "fp": len(predicted - gold), "fn": len(gold - predicted),
            "covered": covered, "gold": len(gold),
            "protected": len(protected),
            "protected_masked": sum(any(a < y and b > x for x, y in intervals) for a, b in protected)}


def metrics(counts):
    tp, fp, fn = counts.get("tp", 0), counts.get("fp", 0), counts.get("fn", 0)
    precision = tp / (tp+fp) if tp+fp else None
    recall = tp / (tp+fn) if tp+fn else None
    return {**dict(counts), "precision": precision, "recall": recall,
            "f1": 2*tp / (2*tp+fp+fn) if 2*tp+fp+fn else None,
            "coverage": counts.get("covered", 0) / counts["gold"] if counts.get("gold") else None}


def aggregate(samples):
    total = Counter()
    types = {kind: Counter() for kind in KINDS}
    failures = []
    for row, predicted in samples:
        gold = [(s["start"], s["end"], s["kind"]) for s in row["entities"]]
        counts = score_sample(gold, predicted, row.get("protected", ()))
        total.update(counts)
        if counts["fp"] or counts["fn"] or counts["protected_masked"]:
            failures.append({"id": row["id"], **counts})  # safe report: no text/PII values
        for kind in KINDS:
            types[kind].update(score_sample([s for s in gold if s[2] == kind],
                                            [s for s in predicted if s[2] == kind]))
    values = [metrics(c)["f1"] for c in types.values() if c.get("gold")]
    return {"micro": metrics(total), "per_type": {k: metrics(c) for k, c in sorted(types.items())},
            "macro_f1": sum(values)/len(values) if values else None,
            "documents_with_errors": len(failures), "failures": failures}
