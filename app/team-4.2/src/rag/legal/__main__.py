"""CLI kho luật: python -m rag.legal <crawl|build|show|report|fixture|graph>. Dữ liệu ở DATA_DIR/legal/.

`crawl` / `build` / `import-supplement` đi qua cổng `apply_change` (như upload của server): dựng -> phân tích tác động
trên hợp đồng thật -> cổng tự động -> công bố cùng bản phát hành. Cổng giữ lại -> mục `held`, thoát mã 3 (Admin áp dụng ở
trang Thay đổi luật hoặc `python -m rag.watch approve`); đang có lần cập nhật khác (vd. server đang áp dụng một upload)
-> thoát mã 2, không ghi gì. `show` / `report` đọc snapshot đang công bố. Server đang chạy KHÔNG tự chuyển chat sang
snapshot do CLI công bố: nó thấy snapshot đó ở lần "Dựng lại chỉ mục" (POST /api/legal/reindex) hoặc lần ghi kế tiếp
của server (upload / quyết định duyệt).

`graph build|check|status`: đồ thị luật trong Neo4j (LEGAL_GRAPH=1, NEO4J_*), dựng từ snapshot đang công bố.
Công bố xong tự đồng bộ đồ thị khi LEGAL_GRAPH=1 (kết quả ghi trên bản phát hành); Neo4j sập chỉ in cảnh báo.
"""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import sys
from datetime import date
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[3]
from rag.legal.seeds_path import default_seeds_path  # noqa: E402

DEFAULT_SEEDS = default_seeds_path()


def _legal_dir() -> Path:
    from rag.config import Settings

    return Settings.load().data_dir / "legal"


LOCKED_MESSAGE = "Đang có lần cập nhật kho khác, thử lại sau"
HELD_EXIT = 3


def _snapshots():
    from rag.legal.snapshots import SnapshotManager

    return SnapshotManager(_legal_dir())


def _service():
    """Service trên snapshot đang công bố (chỉ đọc)."""
    from rag.legal.service import LegalService

    return LegalService(_snapshots().store())


def _sync_graph(store=None) -> dict:
    """Đồng bộ đồ thị luật với snapshot đang công bố. Tắt / Neo4j sập: chỉ trả trạng thái."""
    from rag.legal.graph.service import open_store, sync_legal_graph

    _legal_dir()                                        # nạp .env
    own = store is None
    try:
        store = store or open_store()
    except ValueError as e:
        return {"status": "disabled", "error": str(e)}
    try:
        result = sync_legal_graph(_snapshots(), store)
    finally:
        if own and store is not None:
            store.close()
    result.pop("errors", None) if result.get("status") != "invalid" else None
    if "report" in result:
        result["report"] = {k: result["report"][k] for k in ("nodes", "edges", "refs")}
    return result


def _context():
    """Bối cảnh W05 của CLI: kho luật + kho hợp đồng THẬT (như `python -m rag.watch`). Mở nó là gắn cổng vào kho; thiếu kho
    hợp đồng thì lỗi chứ không bỏ qua tính ảnh hưởng."""
    from rag.watch.__main__ import _context as open_watch_context

    legal = _legal_dir()
    return open_watch_context(legal=legal, data=legal.parent)


def _through_gateway(change_set, source: str) -> int:
    from rag.watch.gateway import apply_change

    ctx = _context()
    return _report(ctx, apply_change(ctx, change_set, source=source, actor=_user()))


def _report(ctx, res) -> int:
    """In kết quả qua cổng dạng JSON. 0 = đã áp dụng, 3 = bị giữ, 1 = lỗi."""
    payload = res.item.payload
    out: dict = {"status": res.status, "item_id": res.item.item_id, "digest": payload.get("digest"),
                 "documents": sorted({d["document_key"] for d in payload.get("diff") or []})}
    if res.status == "applied":
        out["snapshot_id"] = res.snapshot_id
        out["release_id"] = res.release.release_id if res.release else None
        out["graph"] = (ctx.releases.get(res.release.release_id).notes.get("graph") if res.release else None)
    else:
        out["reasons"] = [f.reason for f in res.findings if not f.ok] or [res.error or "Cần Admin xử lý"]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if res.status == "applied":
        return 0
    if res.status == "held":
        print(f"Thay đổi chưa được áp dụng: cổng giữ lại, cần Admin xử lý (mục {res.item.item_id}). Mở trang Thay đổi "
              f"luật để xem và áp dụng, hoặc chạy: python -m rag.watch approve {res.item.item_id} --note \"<ghi chú>\" "
              f"--digest {payload.get('digest')}", file=sys.stderr)
        return HELD_EXIT
    print(f"Thay đổi lỗi khi qua cổng: {res.error}", file=sys.stderr)
    return 1


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - không có biến môi trường người dùng
        return "cli"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m rag.legal", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    crawl = sub.add_parser("crawl", help="tải seed + tự tìm văn bản liên quan từ vbpl.vn")
    crawl.add_argument("--seeds", type=Path, default=DEFAULT_SEEDS)
    crawl.add_argument("--max-depth", type=int, default=2)
    sub.add_parser("build", help="lập thao tác + dựng phiên bản cho mọi luật trong kho")
    show = sub.add_parser("show", help="nội dung một luật tại một ngày")
    show.add_argument("key")
    show.add_argument("--as-of", required=True, type=date.fromisoformat)
    show.add_argument("--provision", help="vd. d60.k3")
    sub.add_parser("report", help="thống kê thao tác / phiên bản / mục duyệt")
    supp = sub.add_parser("import-supplement", help="nạp văn bản đã tải (supplements/<phạm vi>/fetch-report.json) vào snapshot mới")
    supp.add_argument("report", type=Path)
    graph = sub.add_parser("graph", help="đồ thị luật trong Neo4j: build (dựng + công bố), check (chỉ dựng), status")
    graph.add_argument("action", choices=["build", "check", "status"])
    fixture = sub.add_parser("fixture", help="lưu text của văn bản (Luật) làm fixture test")
    fixture.add_argument("numbers", nargs="+")
    fixture.add_argument("--type", default="Luật")
    fixture.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    from rag.legal.snapshots import WriteLockedError
    from rag.watch.releases import DriftError
    from rag.watch.store import BusyError

    try:
        return _run(args)
    except WriteLockedError:
        print(LOCKED_MESSAGE)
        return 2
    except BusyError as exc:
        print(str(exc))
        return 2
    except DriftError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError as exc:               # vd. báo cáo tải không có văn bản nào để nạp
        print(str(exc), file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    if args.cmd == "crawl":
        from rag.watch.changeset import ChangeSet

        return _through_gateway(ChangeSet("crawl", {"seeds": str(args.seeds), "max_depth": args.max_depth,
                                                    "raw_dir": str(_legal_dir() / "raw")}), "cli:crawl")
    elif args.cmd == "import-supplement":
        from rag.legal.supplement import import_supplement

        ctx = _context()
        return _report(ctx, import_supplement(ctx, args.report, actor=_user()))
    elif args.cmd == "build":
        from rag.watch.changeset import ChangeSet

        return _through_gateway(ChangeSet("build", {}), "cli:build")
    elif args.cmd == "graph":
        from rag.legal.graph.service import build_current, graph_status, open_store

        if args.action == "check":
            build, errors = build_current(_snapshots())
            print(json.dumps({"errors": errors, "report": build.report}, ensure_ascii=False, indent=2))
            return 1 if errors else 0
        _legal_dir()                                    # nạp .env trước khi đọc LEGAL_GRAPH / NEO4J_*
        store = open_store()
        if store is None:
            print("Đồ thị luật đang tắt: đặt LEGAL_GRAPH=1 và NEO4J_PASSWORD")
            return 1
        try:
            if args.action == "status":
                print(json.dumps(graph_status(_snapshots(), store), ensure_ascii=False, indent=2))
                return 0
            result = _sync_graph(store)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] in ("published", "up_to_date") else 1
        finally:
            store.close()
    elif args.cmd == "show":
        svc = _service()
        for v in svc.store.provisions_as_of(args.key, args.as_of):
            if args.provision and v.provision_id != f"{args.key}#{args.provision}":
                continue
            end = v.valid_to.isoformat() if v.valid_to else "…"
            print(f"{v.provision_id} | {v.valid_from.isoformat()} → {end} | {v.verification_status}"
                  f"{' | ' + ', '.join(v.status_reasons) if v.status_reasons else ''}")
            print("  " + v.text.replace("\n", "\n  "))
    elif args.cmd == "report":
        rep = _service().report()
        rep["operations"] = {f"{p}/{r}": n for (p, r), n in rep["operations"].items()}
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif args.cmd == "fixture":
        import tempfile

        from rag.ingest.vbpl import VbplClient
        from rag.legal.crawl import fetch_document, raw_path_for

        client = VbplClient()
        args.out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:          # fixture: một file phẳng <key>.txt như trước
            for number in args.numbers:
                got = fetch_document(client, args.type, number, Path(tmp))
                if got:
                    path = raw_path_for(args.out, got[0].document_key)
                    path.write_text(got[1] + "\n", encoding="utf-8")
                print(f"{number}: {'ok ' + str(path) if got else 'không tìm thấy'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
