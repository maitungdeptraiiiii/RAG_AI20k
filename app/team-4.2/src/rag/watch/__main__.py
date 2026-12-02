"""CLI W05: `python -m rag.watch <lệnh>` (chạy từ app/team-4.2). In JSON.

  detect [--replay FILE]                         kiểm nguồn một lần (vbpl.vn, hoặc phát lại văn bản đã tải); văn bản
                                                 luật qua cổng thì tự áp dụng (`applied`), không thì giữ lại (`held`)
  loop --every PHÚT [--iterations N] [--replay]  kiểm nguồn theo chu kỳ (Ctrl+C để dừng)
  items [--kind K] [--state S]                   danh sách mục duyệt
  show ITEM                                      chi tiết + lịch sử audit
  approve ITEM --note N [--digest D] | reject ITEM --reason R
                                                 duyệt / từ chối (văn bản luật bị giữ, đề xuất gói, phụ lục); văn bản
                                                 luật cần --digest của bản đã xem (`show ITEM` -> payload.digest)
  releases | rollback RELEASE --reason R         bản phát hành; rollback có kiểm truy xuất (exit 1 nếu lệch)
  reprocess RELEASE                              chạy lại bước nối chuỗi (ảnh hưởng, đề xuất gói, soát lại) cho bản hiện hành
  monitor [--cycle PHÚT]                         số liệu giám sát
Biến môi trường: W05_DIR (mặc định data/team-4.2/w05), W05_LEGAL_DIR (mặc định data/team-4.2/legal)."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path


def _user() -> str:
    return os.environ.get("USERNAME") or os.environ.get("USER") or getpass.getuser() or "cli"


def _llm():
    from rag.config import Settings
    from rag.generate.llm import OpenAIChatLLM
    s = Settings.load()
    return OpenAIChatLLM(s.llm_model, temperature=s.llm_temperature, base_url=s.llm_base_url, api_key=s.llm_api_key,
                         cache=None)


def _published_hook(ctx):
    """Sau mỗi bản phát hành: nối chuỗi và đồng bộ đồ thị luật (đồ thị là phần phụ, lỗi chỉ cảnh báo)."""
    def hook(old, new):
        from rag.watch import after_release
        after_release(ctx, old, new)
        graph = {"status": "disabled"}
        try:
            from rag.legal.graph.service import open_store, sync_legal_graph
            store = open_store()
            if store is not None:
                try:
                    graph = sync_legal_graph(ctx.snapshots, store, release=new,
                                              base_snapshot_id=old.legal_snapshot_id)
                finally:
                    store.close()
        except Exception as exc:  # noqa: BLE001 — đồ thị là phần phụ, không làm hỏng bản phát hành
            graph = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            print(f"[cảnh báo] chưa đồng bộ được đồ thị luật: {exc}", file=sys.stderr)
        ctx.releases.record_graph(new.release_id, graph)
    return hook


def _context(legal: Path | None = None, data: Path | None = None):
    """Bối cảnh thật: kho luật + W05 + kho hợp đồng theo Settings; sau mỗi bản phát hành nối chuỗi và đồng bộ đồ thị.
    Mở bối cảnh gắn cổng vào kho luật, nên mọi CLI ghi kho (`rag.watch`, `rag.legal`) phải mở bằng hàm này (kho hợp đồng
    thật: cổng cần nó để tính ảnh hưởng). `legal` / `data`: thư mục kho luật / dữ liệu khi không theo Settings."""
    from rag.config import Settings
    from rag.contracts.store import ContractStore
    from rag.legal.snapshots import SnapshotManager
    from rag.watch import open_context
    data = Path(data) if data is not None else Settings.load().data_dir
    legal = Path(legal) if legal is not None else Path(os.environ.get("W05_LEGAL_DIR") or data / "legal")
    w05 = Path(os.environ.get("W05_DIR") or data / "w05")
    contracts = ContractStore(Path(os.environ.get("W05_CONTRACTS_DIR") or data / "contracts"))
    from rag.temporal import wiring
    snapshots = SnapshotManager(legal)
    return open_context(data, llm_factory=_llm, contracts=lambda: contracts, snapshots=snapshots,
                        w05_dir=w05, on_published=_published_hook,
                        prepare_index=wiring.cli_prepare_index(Settings.load(), snapshots))


def _item(it) -> dict:
    d = asdict(it)
    d["created_at"], d["updated_at"] = it.created_at.isoformat(), it.updated_at.isoformat()
    return d


def _source(ctx, replay: Path | None):
    from rag.watch.detect import ReplaySource, VbplSource
    if replay is not None:
        return ReplaySource(replay), "replay"
    from rag.ingest.vbpl import VbplClient
    return VbplSource(VbplClient(), ctx.snapshots.legal_dir / "raw"), "vbpl"


def _approve(ctx, item_id: str, note: str, digest: str | None):
    from rag.watch.appendix import approve_amendment
    from rag.watch.law_flow import apply_law_change
    from rag.watch.pack_change import approve_pack_change
    item = ctx.ws.get(item_id)
    kind = item.kind
    if kind == "law_change":      # CLI: người duyệt đã đối chiếu digest; phiên bản nội dung lấy theo mục hiện tại
        return apply_law_change(ctx, item_id, actor=_user(), note=note, digest=digest or "",
                                content_version=item.content_version)
    if kind == "pack_change":
        return approve_pack_change(ctx, item_id, actor=_user(), note=note)
    if kind == "amendment":
        return approve_amendment(ctx.ws, item_id, actor=_user(), note=note)
    raise ValueError(f"Mục loại {kind} không có bước duyệt")


def _reject(ctx, item_id: str, reason: str):
    kind = ctx.ws.get(item_id).kind
    if kind == "source_error":
        return ctx.ws.transition(item_id, "dismissed", actor=_user(), action="dismiss", reason=reason)
    if kind == "law_change":
        from rag.watch.law_flow import reject_law_change
        return reject_law_change(ctx, item_id, actor=_user(), reason=reason)
    return ctx.ws.transition(item_id, "rejected", actor=_user(), action="reject", reason=reason)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):          # trước parse_args: --help cũng in tiếng Việt trên console cp1252
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m rag.watch", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("detect")
    p.add_argument("--replay", type=Path)
    p = sub.add_parser("loop")
    p.add_argument("--every", type=float, required=True, help="phút giữa hai lần kiểm")
    p.add_argument("--iterations", type=int, default=0, help="0 = chạy mãi")
    p.add_argument("--replay", type=Path)
    p = sub.add_parser("items")
    p.add_argument("--kind")
    p.add_argument("--state")
    p = sub.add_parser("show")
    p.add_argument("item")
    p = sub.add_parser("approve")
    p.add_argument("item")
    p.add_argument("--note", required=True)
    p.add_argument("--digest", help="digest của bản đã xem (bắt buộc với văn bản luật bị giữ)")
    p = sub.add_parser("reject")
    p.add_argument("item")
    p.add_argument("--reason", required=True)
    sub.add_parser("releases")
    p = sub.add_parser("rollback")
    p.add_argument("release")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("reprocess")
    p.add_argument("release")
    p = sub.add_parser("monitor")
    p.add_argument("--cycle", type=int, default=60)
    args = parser.parse_args(argv)
    from rag.watch.releases import DriftError
    try:
        out, code = _run(args)
    except (KeyError, ValueError, DriftError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return code


def _run(args) -> tuple[object, int]:
    from rag.watch.detect import run_detection
    from rag.watch.monitor import monitor_summary, rollback_and_verify
    ctx = _context()
    if args.cmd == "detect":
        src, mode = _source(ctx, args.replay)
        return run_detection(ctx.ws, ctx.snapshots, src, mode=mode, ctx=ctx), 0
    if args.cmd == "loop":
        src, mode = _source(ctx, args.replay)
        results, n = [], 0
        try:
            while True:
                results.append(run_detection(ctx.ws, ctx.snapshots, src, mode=mode, ctx=ctx))
                n += 1
                if args.iterations and n >= args.iterations:
                    break
                time.sleep(max(0.0, args.every * 60))
        except KeyboardInterrupt:
            pass
        return results, 0
    if args.cmd == "items":
        states = [args.state] if args.state else None
        return [_item(i) for i in ctx.ws.list(kind=args.kind, states=states)], 0
    if args.cmd == "show":
        it = ctx.ws.get(args.item)
        return {"item": _item(it), "audit": [{**asdict(a), "at": a.at.isoformat()} for a in ctx.ws.audit(args.item)]}, 0
    if args.cmd == "approve":
        return _item(_approve(ctx, args.item, args.note, args.digest)), 0
    if args.cmd == "reject":
        return _item(_reject(ctx, args.item, args.reason)), 0
    if args.cmd == "releases":
        return [r.to_json() for r in ctx.releases.list()], 0
    if args.cmd == "rollback":
        out = rollback_and_verify(ctx, args.release, actor=_user(), reason=args.reason)
        return out, 0 if out["probes"]["passed"] else 1
    if args.cmd == "reprocess":
        from rag.watch import reprocess_release
        return reprocess_release(ctx, args.release, actor=_user()), 0
    if args.cmd == "monitor":
        return monitor_summary(ctx, cycle_minutes=args.cycle), 0
    raise ValueError(args.cmd)


if __name__ == "__main__":
    raise SystemExit(main())
