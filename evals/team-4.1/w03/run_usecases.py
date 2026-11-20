"""Chạy kịch bản W03 (usecases.jsonl) qua POST /agent/chat?debug=true, đúng đường production.

    python evals/team-4.1/w03/run_usecases.py [--base-url http://127.0.0.1:8000] [--only id1,id2]

Mỗi kịch bản gửi lần lượt từng lượt user; history là các lượt trước (user + câu trả lời của bot),
như UI. `when` chỉ để đối chiếu khi đọc kết quả, không rẽ nhánh. Chưa có `expected` nên chỉ đo
hành vi: tool đã gọi và trạng thái, số lượt gọi tool, behavior, stop_reason, kiểm tra con số,
cảnh báo, latency, token. Không cần thư viện ngoài.
"""

from __future__ import annotations

import argparse
import json
import statistics
import urllib.error
import urllib.request
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).parent
MAX_HISTORY = 10  # Như frontend (api.ts): 10 lượt gần nhất, mỗi lượt tối đa 4000 ký tự


def post(base_url: str, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        f"{base_url}/api/v1/agent/chat?debug=true",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def turn_record(index: int, turn: dict, r: dict) -> dict:
    trace = r.get("trace") or []
    tools = [e for e in trace if e.get("type") == "tool"]
    searches = [e for e in trace if e.get("type") == "search"]
    number = next((e for e in trace if e.get("type") == "number_check"), None)
    policy = next((e for e in trace if e.get("type") == "policy"), {})
    usage = r.get("usage") or {}
    return {
        "turn": index,
        "when": turn.get("when"),
        "user": turn["user"],
        "answer": r["answer"],
        "behavior": r["behavior"],
        "stop_reason": r["stop_reason"],
        "policy": policy.get("branch"),
        "llm_calls": r["llm_calls"],
        # Mọi lượt gọi tool LLM chọn (search_docs + tool bảng), theo thứ tự
        "tool_calls": [
            {
                "tool": s["tool"],
                "arguments": s["arguments"],
                **({"error": s["error"]} if s.get("error") else {}),
            }
            for s in r.get("steps", [])
        ],
        "table_status": [{"tool": e["name"], "status": e["status"]} for e in tools],
        "search_calls": len(searches),
        "tool_outputs": [o["tool"] for o in r.get("tool_outputs", [])],
        "number_check": number,
        "warnings": r.get("warnings", []),
        "citations": len(r.get("citations", [])),
        "locations": len(r.get("locations", [])),
        "needs_user_location": r.get("needs_user_location", False),
        "latency_ms": r["latency_ms"],
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cost_usd": usage.get("cost_usd"),
        "llm_model": r.get("llm_model"),
        "prompt_version": r.get("prompt_version"),
        "trace_id": r.get("trace_id"),
    }


def run_scenario(scenario: dict, base_url: str, timeout: float) -> dict:
    session, history, turns = str(uuid.uuid4()), [], []
    for i, turn in enumerate(scenario["turns"], start=1):
        body = {
            "question": turn["user"],
            "history": [{**h, "content": h["content"][:4000]} for h in history[-MAX_HISTORY:]],
            "session_id": session,
        }
        try:
            r = post(base_url, body, timeout)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            detail = e.read().decode()[:300] if isinstance(e, urllib.error.HTTPError) else ""
            turns.append({"turn": i, "user": turn["user"], "error": f"{e!r} {detail}"[:400]})
            break  # Lượt sau phụ thuộc câu trả lời lượt này
        turns.append(turn_record(i, turn, r))
        history += [
            {"role": "user", "content": turn["user"]},
            {"role": "assistant", "content": r["answer"]},
        ]
    return {
        "id": scenario["id"],
        "group": scenario["group"],
        "context": scenario["context"],
        "turns": turns,
    }


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, round(q * (len(values) - 1)))]


def summarize(rows: list[dict]) -> dict:
    turns = [t for r in rows for t in r["turns"] if "error" not in t]
    errors = [(r["id"], t["turn"]) for r in rows for t in r["turns"] if "error" in t]
    checked = [t["number_check"] for t in turns if t["number_check"]]
    latency = [t["latency_ms"] for t in turns]
    by_group = {}
    for r in rows:
        ts = [t for t in r["turns"] if "error" not in t]
        by_group.setdefault(r["group"], Counter()).update(t["behavior"] for t in ts)
    return {
        "scenarios": len(rows),
        "turns": len(turns),
        "errors": errors,
        "behavior": Counter(t["behavior"] for t in turns),
        "stop_reason": Counter(t["stop_reason"] for t in turns),
        "policy": Counter(t["policy"] for t in turns),
        "tool_calls_per_turn": Counter(len(t["tool_calls"]) for t in turns),
        "turns_over_2_tool_calls": [
            (r["id"], t["turn"])
            for r in rows
            for t in r["turns"]
            if "error" not in t and len(t["tool_calls"]) > 2
        ],
        "tools_used": Counter(c["tool"] for t in turns for c in t["tool_calls"]),
        "table_status": Counter(
            f"{s['tool']}:{s['status']}" for t in turns for s in t["table_status"]
        ),
        "number_check": {
            "checked": len(checked),
            "flagged": sum(bool(c["unmatched"]) for c in checked),
            "repaired": sum(bool(c["repaired"]) for c in checked),
            "still_warned": sum(bool(c["remaining"]) for c in checked),
        },
        "turns_with_warnings": sum(bool(t["warnings"]) for t in turns),
        "latency_ms_p50": pct(latency, 0.5),
        "latency_ms_p95": pct(latency, 0.95),
        "llm_calls_mean": round(statistics.mean(t["llm_calls"] for t in turns), 2)
        if turns
        else None,
        "tokens": {
            "input": sum(t["input_tokens"] for t in turns),
            "output": sum(t["output_tokens"] for t in turns),
        },
        "cost_usd": round(sum(t["cost_usd"] or 0 for t in turns), 4),
        "by_group": by_group,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--cases", type=Path, default=HERE / "usecases.jsonl")
    parser.add_argument("--only", help="chỉ chạy các id này, phân cách bằng dấu phẩy")
    parser.add_argument("--workers", type=int, default=3, help="số kịch bản chạy song song")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--out-dir", type=Path, default=HERE / "runs")
    args = parser.parse_args()

    scenarios = [
        json.loads(line)
        for line in args.cases.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.only:
        wanted = set(args.only.split(","))
        scenarios = [s for s in scenarios if s["id"] in wanted]
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(lambda s: run_scenario(s, args.base_url, args.timeout), scenarios))

    first = next((t for r in rows for t in r["turns"] if "error" not in t), {})
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    model = (first.get("llm_model") or "na").replace("/", "_")
    tag = f"{stamp}__{first.get('prompt_version', 'na')}__{model}"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / f"{tag}.jsonl"
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    summary = summarize(rows)
    (args.out_dir / f"{tag}.summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Kết quả: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
