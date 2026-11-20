"""Dựng trang HTML xem kết quả từng kịch bản từ một run của run_usecases.py.

    python evals/team-4.1/w03/render_results.py evals/team-4.1/w03/runs/<tag>.jsonl

Đọc thêm `<tag>.summary.json`, `<tag>.verdicts.json` (đánh giá tay, tùy chọn) và usecases.jsonl;
ghi `<tag>.html` cạnh run. Dữ liệu nhúng trong file, mở trực tiếp bằng trình duyệt.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).parent


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--cases", type=Path, default=HERE / "usecases.jsonl")
    args = parser.parse_args()

    stem = args.run.with_suffix("")
    rows = [json.loads(line) for line in args.run.read_text(encoding="utf-8").splitlines() if line]
    cases = {
        c["id"]: c
        for c in (
            json.loads(line) for line in args.cases.read_text(encoding="utf-8").splitlines() if line
        )
    }
    data = {
        "run": args.run.name,
        "summary": read_json(stem.with_name(stem.name + ".summary.json"), {}),
        "verdicts": read_json(stem.with_name(stem.name + ".verdicts.json"), {}),
        "rows": [
            r
            | {
                "behaviors": cases.get(r["id"], {}).get("behaviors", []),
                "group_name": cases.get(r["id"], {}).get("group_name", r["group"]),
            }
            for r in rows
        ],
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = stem.with_name(stem.name + ".html")
    template = (HERE / "results_template.html").read_text(encoding="utf-8")
    out.write_text(template.replace("/*DATA*/", payload), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
