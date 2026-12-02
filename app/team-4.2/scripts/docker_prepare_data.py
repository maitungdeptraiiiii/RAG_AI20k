"""Chuẩn bị kho luật di động để đóng vào image Docker (xem docker/README.md).

    .venv/Scripts/python.exe scripts/docker_prepare_data.py \
        --src data/team-4.2/legal --out data/docker-build/legal --target /app/data/team-4.2/legal

Thêm `--present data/team-4.2/w05-present` để đóng cả bộ trình diễn W05 (before / after / rolledback, đã đổi đường dẫn,
snapshot dùng chung chỉ một lần) vào data/docker-build/present.tar. Cần dựng bộ trình diễn trước:
scripts/w05_present_prepare.py (rồi --rollback-only). Server phải tắt (kho vector bị khóa).

Exit 1 nếu có văn bản thiếu file gốc.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import shutil  # noqa: E402

from rag.legal.portable import prepare_legal  # noqa: E402
from rag.legal.seeds_path import default_seeds_path  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=Path("data/team-4.2/legal"))
    ap.add_argument("--out", type=Path, default=Path("data/docker-build/legal"))
    ap.add_argument("--target", default="/app/data/team-4.2/legal")
    ap.add_argument("--present", type=Path, default=None, help="thư mục bộ trình diễn (w05-present) cần đóng gói")
    args = ap.parse_args()
    if args.out.exists():
        shutil.rmtree(args.out)
    result = prepare_legal(args.src, args.out, args.target)
    seeds = default_seeds_path()                      # luật gốc W05 theo dõi -> /app/config/seeds.yaml
    if seeds is None or not seeds.is_file():
        print("Không thấy seeds.yaml (đặt LEGAL_SEEDS)", file=sys.stderr)
        return 1
    shutil.copy2(seeds, args.out.parent / "seeds.yaml")
    if args.present is not None:
        from rag.watch import present

        target_root = args.target.rsplit("/legal", 1)[0]
        tar_path = args.out.parent / "present.tar"
        tar_path.unlink(missing_ok=True)
        info = present.export_portable(args.present, tar_path, tmp_dir=args.out.parent / "tmp-export",
                                       target_root=target_root)
        shutil.rmtree(args.out.parent / "tmp-export", ignore_errors=True)
        result["present"] = info
    print(json.dumps({**result, "missing": result["missing"][:20], "missing_count": len(result["missing"])},
                     ensure_ascii=False, indent=2))
    return 1 if result["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
