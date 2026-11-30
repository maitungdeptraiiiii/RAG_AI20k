"""Chuẩn bị kho luật di động để đóng vào image Docker (xem docker/README.md).

    .venv/Scripts/python.exe scripts/docker_prepare_data.py \
        --src data/team-4.2/legal --out data/docker-build/legal --target /app/data/team-4.2/legal

Exit 1 nếu có văn bản thiếu file gốc.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rag.legal.portable import prepare_legal  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=Path("data/team-4.2/legal"))
    ap.add_argument("--out", type=Path, default=Path("data/docker-build/legal"))
    ap.add_argument("--target", default="/app/data/team-4.2/legal")
    args = ap.parse_args()
    result = prepare_legal(args.src, args.out, args.target)
    print(json.dumps({**result, "missing": result["missing"][:20], "missing_count": len(result["missing"])},
                     ensure_ascii=False, indent=2))
    return 1 if result["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
