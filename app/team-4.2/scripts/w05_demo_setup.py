"""Dựng môi trường demo W05 (bản nền thiếu NĐ 293/2025 + bộ gói thiếu kỳ 2026, nguồn phát lại, hợp đồng mẫu).

Chạy từ app/team-4.2:
  .venv/Scripts/python.exe scripts/w05_demo_setup.py --legal-dir data/team-4.2/legal --out data/team-4.2/w05-demo
Không ghi gì vào kho thật; in các biến môi trường để chạy server / CLI trên thư mục demo."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rag.watch.demo import build_demo  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legal-dir", type=Path, default=Path("data/team-4.2/legal"))
    ap.add_argument("--out", type=Path, default=Path("data/team-4.2/w05-demo"))
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    out = build_demo(args.legal_dir, args.out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("\nChạy server demo (PowerShell):")
    print("  " + "; ".join(f"$env:{e.split('=', 1)[0]}='{e.split('=', 1)[1]}'" for e in out["env"])
          + "; .venv/Scripts/python.exe ui/server.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
