"""Diễn tập toàn chuỗi W05 trên dữ liệu demo mới dựng, LLM thật (một lần, có ghi chi phí):

  phát lại NĐ 293/2025 -> văn bản qua cổng tự áp dụng -> đề xuất gói (LLM, so đáp án repo) -> người sửa sai ngày ->
  cổng rule CHẶN -> sửa lại, duyệt -> soát lại hợp đồng -> phụ lục cho demo-low (LLM) -> kiểm tra -> duyệt -> xuất bản
  -> 2 văn bản DEMO xung đột -> rollback về r-0001 + kiểm truy xuất -> monitor.

Chạy từ app/team-4.2:
  .venv/Scripts/python.exe scripts/w05_rehearsal.py --out data/team-4.2/w05-rehearsal \
      --results ../../evals/team-4.2/results/w05/rehearsal
Thư mục --out phải trống (không ghi vào kho thật)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

GOLD = {"I": 5310000, "II": 4730000, "III": 4140000, "IV": 3700000}      # concepts.yaml repo, kỳ 2026-01-01


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legal-dir", type=Path, default=Path("data/team-4.2/legal"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--results", type=Path, required=True)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from rag.watch.demo import build_demo
    t0 = time.monotonic()
    steps: list[dict] = []

    def step(name: str, **data) -> None:
        steps.append({"step": name, "t": round(time.monotonic() - t0, 1), **data})
        print(f"[{steps[-1]['t']:>7}s] {name}: {json.dumps(data, ensure_ascii=False, default=str)[:300]}", flush=True)

    setup = build_demo(args.legal_dir, args.out)
    step("dựng demo", **{k: setup[k] for k in ("legal_snapshot", "removed", "release")})
    for e in setup["env"]:
        k, v = e.split("=", 1)
        os.environ[k] = v
    from rag.watch import appendix as ap_
    from rag.watch.__main__ import _context
    from rag.watch.detect import ReplaySource, run_detection
    from rag.watch.law_flow import apply_law_change, edit_law_change
    from rag.watch.monitor import monitor_summary, rollback_and_verify
    from rag.watch.pack_change import approve_pack_change, edit_pack_change
    ctx = _context()
    w05 = Path(os.environ["W05_DIR"])

    out = run_detection(ctx.ws, ctx.snapshots, ReplaySource(w05 / "replay.json"), mode="replay", ctx=ctx)
    law = out["new_items"][0]
    it = ctx.ws.get(law)
    step("phát hiện", items=out["new_items"], watched=it.payload["watched_targets"])
    step("áp dụng văn bản luật", state=it.state, release=it.payload.get("release_id"),
         gates=[g["reason"] for g in it.payload.get("gates") or [] if not g["ok"]])
    packs = ctx.ws.list(kind="pack_change")
    pack = packs[0]
    prop = pack.payload["proposal"] or {}
    match = {k: prop.get("values", {}).get(k) == v for k, v in GOLD.items()}
    step("đề xuất gói (LLM)", proposal=prop, errors=pack.payload["errors"], warnings=pack.payload["warnings"],
         gold_match=match, valid_from_ok=prop.get("valid_from") == "2026-01-01")
    impacts = {i.contract_id: i.state for i in ctx.ws.list(kind="impact")}
    step("ảnh hưởng trước khi duyệt gói", impacts=impacts)

    if pack.state == "published":                 # đề xuất đạt cổng rule: tự áp dụng, nhãn "tự động, chưa người xem"
        step("duyệt gói", state=pack.state, release=pack.payload.get("release_id"), label=pack.payload.get("label"))
    else:
        wrong = edit_pack_change(ctx, pack.item_id, actor="rehearsal", proposal={**prop, "valid_from": "2025-01-01"},
                                 expected_version=pack.content_version)
        blocked = approve_pack_change(ctx, pack.item_id, actor="rehearsal", note="thử ngày sai")
        step("cổng rule với ngày sai", warnings=wrong.payload["warnings"], state=blocked.state,
             reason=ctx.ws.audit(pack.item_id)[-1].reason)
        fixed = edit_pack_change(ctx, pack.item_id, actor="rehearsal", proposal=prop, expected_version=blocked.content_version)
        ok = approve_pack_change(ctx, pack.item_id, actor="rehearsal", note="khớp bảng Vùng")
        step("duyệt gói", state=ok.state, release=ok.payload.get("release_id"), errors=fixed.payload["errors"])
    impacts = {i.contract_id: (i.state, [(d["before"], d["after"]) for d in i.payload.get("diff", [])])
               for i in ctx.ws.list(kind="impact")}
    step("soát lại", impacts=impacts, alerts=[(a["contract_id"], a["level"]) for a in ctx.ws.alerts()],
         amendments=[(a.item_id, a.contract_id) for a in ctx.ws.list(kind="amendment")])

    amend = next(a for a in ctx.ws.list(kind="amendment") if a.contract_id == "demo-low")
    ap_.propose_outline(ctx, amend.item_id, actor="rehearsal")
    d = ap_.write_draft(ctx, amend.item_id, actor="rehearsal")
    c = ap_.check_draft(ctx, amend.item_id, actor="rehearsal")
    step("phụ lục demo-low", outline=d.payload["outline"]["items"], uncited=[a["uncited"] for a in d.payload["draft"]["articles"]],
         check=c.payload["check"], state=c.state)
    if c.state == "checked":
        ap_.approve_amendment(ctx.ws, amend.item_id, actor="rehearsal", note="ok")
        ap_.publish_amendment(ctx.ws, amend.item_id, actor="rehearsal")
        name, data = ap_.render_amendment(ctx.ws, amend.item_id)
        args.results.mkdir(parents=True, exist_ok=True)
        (args.results / name).write_bytes(data)
        step("xuất bản phụ lục", file=name)

    out = run_detection(ctx.ws, ctx.snapshots, ReplaySource(w05 / "replay-conflict.json"), mode="replay", ctx=ctx)
    a, b = out["new_items"]                       # A tự áp dụng, B bị giữ vì xung đột
    item_b = ctx.ws.get(b)
    refused = ctx.ws.audit(b)[-1].reason
    conflicted = [o["operation_id"] for o in item_b.payload["op_preview"] if o["conflicted"]]
    item_b = edit_law_change(ctx.ws, b, actor="rehearsal", edits={"op_decisions": {o: "reject" for o in conflicted}},
                             expected_version=item_b.content_version)
    final_b = item_b
    for _ in range(2):                            # lần đầu nội dung khác bản đã xem, lần hai áp dụng
        if final_b.state == "held":
            final_b = apply_law_change(ctx, b, actor="rehearsal", note="bỏ thao tác trùng của B",
                                       digest=final_b.payload["digest"])
    store = ctx.snapshots.store()
    op_status = {o: store.operation(o).review_status for o in conflicted}
    still_conflicted = [v.provision_id for k in {store.operation(o).target_document_key for o in conflicted}
                        for v in store.versions(k) if v.verification_status == "conflicted"]
    step("xung đột", refused=refused, conflicted=conflicted, b_state=final_b.state, op_status=op_status,
         still_conflicted=still_conflicted,
         amendments_waiting=len(ctx.ws.list(kind="amendment", states=("brief", "outline", "draft", "checked"))))

    rb = rollback_and_verify(ctx, "r-0001", actor="rehearsal", reason="diễn tập rollback")
    step("rollback", release=rb["release"]["release_id"], probes=rb["probes"],
         amendments_open=len(ctx.ws.list(kind="amendment", states=("brief", "outline", "draft", "checked", "approved"))))
    mon = monitor_summary(ctx, cycle_minutes=60)
    step("monitor", llm=mon["llm"], queue=mon["queue"], last_gate=mon["last_gate"], alerts_open=mon["alerts_open"])
    args.results.mkdir(parents=True, exist_ok=True)
    (args.results / "rehearsal.json").write_text(json.dumps({"steps": steps, "releases": [r.to_json() for r in ctx.releases.list()]},
                                                             ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    for p in (ctx.w05_dir / "regression").glob("*/REPORT.md"):
        dst = args.results / "regression" / p.parent.name
        dst.mkdir(parents=True, exist_ok=True)
        (dst / "REPORT.md").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Xong sau {round(time.monotonic() - t0)}s -> {args.results}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
