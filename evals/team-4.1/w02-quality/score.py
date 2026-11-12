"""So findings.jsonl với labels.jsonl: TP/FN/FP theo split và theo mã lỗi.

Đơn vị khớp: (fixture_id, issue_code). Mã có trong nhãn mà không có trong findings là FN;
có trong findings mà không có trong nhãn là FP. Bộ không có lỗi (issues rỗng) chỉ có thể ra FP.

    python score.py [--findings findings.jsonl] [--labels labels.jsonl]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def metrics(c: Counter) -> str:
    tp, fn, fp = c["TP"], c["FN"], c["FP"]
    precision = f"{tp / (tp + fp):.1%}" if tp + fp else "—"
    recall = f"{tp / (tp + fn):.1%}" if tp + fn else "—"
    return f"| {tp} | {fn} | {fp} | {precision} | {recall} |"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--findings", type=Path, default=HERE / "findings.jsonl")
    parser.add_argument("--labels", type=Path, default=HERE / "labels.jsonl")
    args = parser.parse_args()
    labels = {row["fixture_id"]: row for row in read(args.labels)}
    found: dict[str, set[str]] = {}
    for row in read(args.findings):
        found.setdefault(row["fixture_id"], set()).add(row["issue_code"])

    rows, by_split, by_code = [], {}, {}
    for fid, label in sorted(labels.items()):
        expected, observed = set(label["issues"]), found.get(fid, set())
        outcome = (
            [("TP", c) for c in sorted(expected & observed)]
            + [("FN", c) for c in sorted(expected - observed)]
            + [("FP", c) for c in sorted(observed - expected)]
        )
        for kind, code in outcome:
            by_split.setdefault(label["split"], Counter())[kind] += 1
            by_split.setdefault("all", Counter())[kind] += 1
            by_code.setdefault(code, Counter())[kind] += 1
        result = ", ".join(f"{k} {c}" for k, c in outcome) or "TN (không lỗi, không báo)"
        rows.append(f"| {fid} | {label['split']} | {result} |")

    print("| Bộ | Split | Kết quả |\n|---|---|---|")
    print("\n".join(rows))
    print("\n| Phạm vi | TP | FN | FP | Precision | Recall |\n|---|---:|---:|---:|---:|---:|")
    for split in ("dev", "test", "all"):
        print(f"| {split} " + metrics(by_split.get(split, Counter())))
    print("\n| Mã lỗi | TP | FN | FP | Precision | Recall |\n|---|---:|---:|---:|---:|---:|")
    for code, counter in sorted(by_code.items()):
        print(f"| `{code}` " + metrics(counter))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
