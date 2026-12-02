"""Chuẩn bị chế độ trình diễn W05 (chạy MỘT lần trước buổi trình bày, khi server đã tắt).

Dựng `before/` (bản demo: kho luật thiếu NĐ 293/2025, hợp đồng lao động mẫu giao cho User) và `after/` (chạy THẬT luồng
cập nhật luật trên bản sao: phát lại NĐ 293 qua cổng, tự áp dụng, đề xuất gói, tính ảnh hưởng, soát lại hợp đồng).
Có gọi embedder / LLM thật như khi Admin bấm cập nhật luật.

Chạy từ app/team-4.2:
  .venv/Scripts/python.exe scripts/w05_present_prepare.py --owner user_demo
Rồi chạy server với  W05_PRESENT_DIR=data/team-4.2/w05-present  (xem docs/W05_VAN_HANH.md)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def run_after(run: Path) -> dict:
    """Luồng cập nhật luật thật trên `run` (bối cảnh giống CLI `python -m rag.watch detect --replay`)."""
    from rag.watch import present
    from rag.watch.__main__ import _context, _source
    from rag.watch.detect import run_detection

    os.environ.update(present.env_for(run))
    os.environ.setdefault("LAW_AUTO_APPLY", "1")
    ctx = _context()
    src, mode = _source(ctx, Path(os.environ["W05_DIR"]) / "replay.json")
    # Văn bản luật tự áp dụng qua cổng; đề xuất cập nhật gói (AI đọc bảng lương mới) GIỮ LẠI cho Admin duyệt tay lúc
    # trình diễn (duyệt gói chỉ chạy rule, ~20 giây): chứng minh có bước người duyệt.
    import rag.watch.pack_change as pack_change
    pack_change.auto_apply_enabled = lambda: False
    detection = run_detection(ctx.ws, ctx.snapshots, src, mode=mode, ctx=ctx)
    rel = ctx.releases.current()
    laws = [i for i in ctx.ws.list(kind="law_change")]
    impacts = ctx.ws.list(kind="impact", states=("open", "action_needed", "missing_facts", "info"))
    return {"detection": detection, "release": rel.release_id, "legal_snapshot": rel.legal_snapshot_id,
            "law": [{"item_id": i.item_id, "title": i.title, "state": i.state} for i in laws],
            "impacted": [{"contract_id": i.contract_id, "state": i.state} for i in impacts],
            "held": [{"item_id": i.item_id, "kind": i.kind, "title": i.title}
                     for i in ctx.ws.list(states=("held", "proposed"))]}


def run_rollback(run: Path) -> dict:
    """Bước Admin duyệt đề xuất gói rồi rollback về bản đầu, CHẠY THẬT trên `run` (bản sao của 'after')."""
    from rag.watch import present
    from rag.watch.__main__ import _context
    from rag.watch.monitor import rollback_and_verify
    from rag.watch.pack_change import approve_pack_change

    os.environ.update(present.env_for(run))
    ctx = _context()
    for p in ctx.ws.list(kind="pack_change", states=("proposed",)):
        approve_pack_change(ctx, p.item_id, actor="admin_demo", note="Chuẩn bị trình diễn: duyệt đề xuất gói")
    first = ctx.releases.list()[0].release_id
    out = rollback_and_verify(ctx, first, actor="admin_demo", reason="Chạy sẵn khi chuẩn bị trình diễn")
    return {"release": out["release"]["release_id"], "rolled_back_to": first,
            "probes_passed": out["probes"].get("passed"), "probes_checked": out["probes"].get("checked")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legal-dir", type=Path, default=Path("data/team-4.2/legal"))
    ap.add_argument("--out", type=Path, default=Path("data/team-4.2/w05-present"))
    ap.add_argument("--owner", help="tài khoản User nhận các hợp đồng mẫu (bắt buộc khi dựng từ đầu)")
    ap.add_argument("--rollback-only", action="store_true",
                    help="chỉ dựng bản rollback chạy sẵn từ bản 'after' đã có (~2-10 phút), không dựng lại từ đầu")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from rag.watch import present
    if args.rollback_only:
        info = present.prepare_rollback(args.out, run_rollback)
        print(json.dumps(info["rollback"], ensure_ascii=False, indent=2, default=str))
        return 0 if info["rollback"].get("probes_passed") else 1
    if not args.owner:
        ap.error("--owner là bắt buộc khi dựng từ đầu")
    info = present.prepare(args.out, args.legal_dir, args.owner, run_after)
    print(json.dumps(info, ensure_ascii=False, indent=2, default=str))
    if not info["impacted"] or not any(h["kind"] == "pack_change" for h in info["held"]):
        print("CẢNH BÁO: bản 'sau' thiếu hợp đồng bị ảnh hưởng hoặc đề xuất gói chờ duyệt — kiểm tra lại", file=sys.stderr)
        return 1
    print(f"\nXong. Chạy server với W05_PRESENT_DIR={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
