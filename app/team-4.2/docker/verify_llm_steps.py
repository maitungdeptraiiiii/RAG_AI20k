"""Kiểm chứng trong container: duyệt văn bản luật -> LLM đề xuất sửa gói -> duyệt gói -> soát lại -> LLM soạn phụ lục.

    docker compose exec -T app python - < docker/verify_llm_steps.py

Chạy trên dữ liệu demo W05 do entrypoint dựng (mục law_change-0001 chưa duyệt). In từng bước dạng JSON; exit 1 nếu
một bước không đạt kỳ vọng.
"""
import json
import sys
import time

from rag.watch import appendix as ap_
from rag.watch.__main__ import _context
from rag.watch.law_flow import approve_law_change
from rag.watch.monitor import monitor_summary
from rag.watch.pack_change import approve_pack_change

GOLD = {"I": 5310000, "II": 4730000, "III": 4140000, "IV": 3700000}   # gói labor trong repo, kỳ 2026-01-01
T0 = time.time()
ok = True


def step(name, passed=True, **data):
    global ok
    ok = ok and passed
    print(f"\n### [{time.time() - T0:5.0f}s] {'ĐẠT' if passed else 'KHÔNG ĐẠT'} — {name}\n"
          + json.dumps(data, ensure_ascii=False, indent=1, default=str), flush=True)


ctx = _context()
law = next(i for i in ctx.ws.list(kind="law_change") if i.state == "detected")
it = approve_law_change(ctx, law.item_id, actor="docker-verify", note="NĐ 293/2025 thay NĐ 74/2024")
step("duyệt văn bản luật", it.state == "published", state=it.state, release=it.payload.get("release_id"))
if it.state != "published":
    sys.exit(1)
pack = ctx.ws.list(kind="pack_change")[0]
prop = pack.payload["proposal"] or {}
match = {k: prop.get("values", {}).get(k) == v for k, v in GOLD.items()}
step("LLM đề xuất sửa gói", all(match.values()) and prop.get("valid_from") == "2026-01-01",
     values=prop.get("values"), valid_from=prop.get("valid_from"), errors=pack.payload["errors"])
done = approve_pack_change(ctx, pack.item_id, actor="docker-verify", note="khớp bảng Vùng")
step("duyệt gói", done.state == "published", state=done.state, release=done.payload.get("release_id"))
impacts = {i.contract_id: i.state for i in ctx.ws.list(kind="impact")}
step("soát lại", impacts.get("demo-low") == "action_needed", impacts=impacts)
amend = next(a for a in ctx.ws.list(kind="amendment") if a.contract_id == "demo-low")
ap_.propose_outline(ctx, amend.item_id, actor="docker-verify")
ap_.write_draft(ctx, amend.item_id, actor="docker-verify")
checked = ap_.check_draft(ctx, amend.item_id, actor="docker-verify")
step("LLM soạn phụ lục + kiểm tra", checked.state == "checked", state=checked.state, check=checked.payload["check"])
step("chi phí LLM", llm=monitor_summary(ctx, cycle_minutes=60).get("llm"))
sys.exit(0 if ok else 1)
