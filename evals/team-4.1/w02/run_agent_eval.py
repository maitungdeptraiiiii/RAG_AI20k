"""Eval agent loop RAG trên bộ tuần 2. Chạy từ app/team-4.1:
    python ../../evals/team-4.1/w02/run_agent_eval.py \
        --models openai/gpt-4o-mini,openai/gpt-5.4-mini [--rerank-jev 20] [--workers 4]

Câu có xe cụ thể: xe được nêu ở lịch sử hội thoại ("Xe của tôi là VF 3"), agent phải tự lọc.
Câu không xe, so sánh, multi-hop: không có lịch sử. Mẫu xe chỉ lấy từ lời người dùng.

Chỉ số mỗi câu:
- behavior: answer/clarify/abstain đúng `expected_behavior`.
- found: mọi evidence (need_all) hoặc một evidence có trong chunk agent đã lấy (cùng trang/mục + quote).
- cited: như found nhưng chỉ xét chunk được trích dẫn trong câu trả lời.
- leak: số citation thuộc xe không được phép.
- filtered: với câu có xe, agent có gọi search_docs với đúng model.
"""
import argparse
import collections
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, ".")
sys.path.insert(0, str(Path(__file__).parent))
from run_eval import in_scope, load_db_snapshot, make_reranker, norm, rerank_tag  # noqa: E402

from src.agent.loop import run_agent  # noqa: E402
from src.agent.vehicles import detect_models, load_vehicle_names  # noqa: E402
from src.core.config import get_settings, load_agent_config  # noqa: E402
from src.generation.llm.openai_compat import BASE_URLS, OpenAICompatibleLLM  # noqa: E402
from src.generation.prompts import load_prompt  # noqa: E402
from src.retrieval.factory import load_retrievers  # noqa: E402
from src.retrieval.runfile import load_questions  # noqa: E402
from src.storage.db import make_engine, make_session_factory  # noqa: E402
from src.storage.repositories.documents import PostgresDocumentStore  # noqa: E402

HERE = Path(__file__).parent
PRICE = {  # USD / 1M token (input, output) trên OpenRouter, 2026-11-09
    "openai/gpt-4o-mini": (0.15, 0.6),
    "openai/gpt-5.4-mini": (0.75, 4.5),
    "openai/gpt-5.6-luna": (0.2, 1.2),
    "anthropic/claude-sonnet-5.5": (2.0, 10.0),
}


class LockedRetriever:
    """Retrieval (DB, embedder, cache Jev) chạy tuần tự; LLM chạy song song giữa các câu."""

    def __init__(self, base):
        self.base, self.lock, self.method = base, threading.Lock(), "hybrid_rrf"

    def search(self, query, top_k=5, filters=None):
        with self.lock:
            return self.base.search(query, top_k=top_k, filters=filters)


def has(chunks, evidence, info):
    """Mỗi nhóm trong evidence_groups là một dữ kiện, đạt khi có một nguồn bất kỳ của nhóm.

    need_all: mọi nhóm phải đạt; ngược lại một nhóm là đủ.
    """
    hit = [
        any(e.unit() in c.evidence_units() and norm(e.quote or "") in norm(c.text) for c in chunks)
        for e in evidence
    ]
    groups = info.get("evidence_groups") or [[i] for i in range(len(evidence))]
    return (all if info["need_all"] else any)(any(hit[i] for i in g) for g in groups)


def evaluate(q, info, result, documents):
    answer = result.answer
    context = [r.chunk for r in answer.context]
    cited_ids = {c.chunk_id for c in answer.citations}
    cited = [c for c in context if c.chunk_id in cited_ids]
    allowed = set(info["allowed_models"] or [])
    gold = (info["filter"] or {}).get("model")
    row = {
        "behavior_ok": answer.behavior in info.get("accept", [q.expected_behavior]),
        "leak": sum(documents[c.doc_id].get("model") not in (None, *allowed) for c in cited),
        "steps": len(result.steps),
        "llm_calls": result.llm_calls,
        "stop": result.stop_reason,
        "output_format": result.output_format,  # json: qua final_answer; text: văn bản thường
        "in_tok": answer.usage.input_tokens,
        "out_tok": answer.usage.output_tokens,
        "latency_ms": answer.latency_ms,
        "context": [c.chunk_id for c in context],  # Để chấm lại offline khi đổi nhãn
        "cited_ids": [c.chunk_id for c in cited],
    }
    if q.evidence:
        row["found"] = has(context, q.evidence, info)
        row["cited"] = has(cited, q.evidence, info) and row["behavior_ok"]
    if gold:
        row["filtered"] = any(s.arguments.get("model") == gold for s in result.steps)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="openai/gpt-4o-mini,openai/gpt-5.4-mini")
    parser.add_argument("--rerank-jev", type=int, metavar="N", help="số ứng viên đưa vào reranker")
    parser.add_argument("--reranker", default="jev", help="jev hoặc id model rerank (vd. mongodb/rerank-3)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only", help="chỉ chạy các qid này, phân cách bằng dấu phẩy")
    parser.add_argument("--scope", default="rag", choices=["rag", "tool", "all"])
    parser.add_argument("--config-hash", default="211ee764", help="chunk config trong DB")
    parser.add_argument(
        "--prompt", default="prompts/agent.v6.md",
        help="prompt agent, đường dẫn tương đối với configs/ (vd. prompts/agent.v4.md)",
    )
    args = parser.parse_args()

    settings = get_settings()
    config = load_agent_config(settings.config_path)
    version, template = load_prompt(settings.config_path.parent / args.prompt)
    snapshot = load_db_snapshot(settings, args.config_hash)
    # Hình + chú giải như app: v5 trở lên gửi kèm ảnh để LLM chọn số chú thích
    engine = make_engine(settings.database_url)
    figures = PostgresDocumentStore(make_session_factory(engine)).list_figures(list(snapshot.documents))
    engine.dispose()
    names = load_vehicle_names(settings.data_dir / "manifest" / "vehicles.yaml")
    meta = json.loads((HERE / "meta.json").read_text(encoding="utf-8"))
    questions = in_scope(load_questions(HERE / "cases.jsonl"), meta, args.scope)
    if args.only:
        questions = [q for q in questions if q.id in args.only.split(",")]
    key = settings.openrouter_api_key.get_secret_value()
    tag = f"agent-{version}" + (rerank_tag(args.reranker, args.rerank_jev) if args.rerank_jev else "")
    (HERE / "runs").mkdir(exist_ok=True)

    with load_retrievers(settings, snapshot=snapshot, methods=["hybrid_rrf"]) as retrievers:
        base = retrievers["hybrid_rrf"]
        if args.rerank_jev:
            base = make_reranker(base, key, args.reranker, args.rerank_jev)
        retriever = LockedRetriever(base)
        for model in args.models.split(","):
            llm = OpenAICompatibleLLM(api_key=key, model=model, base_url=BASE_URLS["openrouter"])

            def one(q, llm=llm):
                info = meta[q.id]
                vehicle = (info["filter"] or {}).get("model")
                if "history" in info:  # Hội thoại cho sẵn: hỏi lại nhiều lượt, đổi xe
                    history = info["history"]
                elif vehicle and not detect_models([q.question], names):
                    history = [
                        {"role": "user", "content": f"Xe của tôi là {vehicle}."},
                        {"role": "assistant", "content": f"Vâng, tôi sẽ trả lời theo {vehicle}."},
                    ]
                else:
                    history = None
                try:
                    result = run_agent(
                        q.question, llm=llm, retriever=retriever, documents=snapshot.documents,
                        template=template, prompt_version=version, config=config,
                        vehicle_names=names, history=history,
                        figures=figures, image_dir=settings.data_dir / "processed",
                    )
                except Exception as e:  # Ghi lỗi từng câu, không dừng cả lượt
                    return {"qid": q.id, "group": info["group"], "error": repr(e)[:300]}
                return {
                    "qid": q.id, "group": info["group"], "expected": q.expected_behavior,
                    **evaluate(q, info, result, snapshot.documents),
                    "behavior": result.answer.behavior, "answer": result.answer.answer,
                    "tools": [s.model_dump(exclude_defaults=True) for s in result.steps],
                    "figures": [f"{f.figure_id}:{f.callout}" for f in result.figures],
                    # Câu hình: đạt khi trích đúng hình và đúng số chú thích kỳ vọng
                    **({"figure_ok": bool(set(info["figures"]) & {f"{f.figure_id}:{f.callout}" for f in result.figures})}
                       if "figures" in info else {}),
                }

            with ThreadPoolExecutor(args.workers) as pool:
                rows = list(pool.map(one, questions))
            path = HERE / "runs" / f"{snapshot.snapshot_id}__{tag}__{model.replace('/', '_')}.jsonl"
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
            report(model, rows, path)
        if hasattr(base, "reranker"):
            print(f"chi phí rerank ({args.reranker}): ${base.reranker.cost:.4f}")


def report(model, rows, path):
    errors = [r for r in rows if "error" in r]
    ok = [r for r in rows if "error" not in r]
    stats = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in ok:
        for g in (r["group"], "ALL"):
            for k in ("behavior_ok", "found", "cited", "filtered", "leak", "steps", "llm_calls"):
                if k in r:
                    stats[g][k].append(r[k])
    pin, pout = PRICE.get(model, (0, 0))
    tin, tout = sum(r["in_tok"] for r in ok), sum(r["out_tok"] for r in ok)
    lat = sorted(r["latency_ms"] for r in ok) or [0]
    print(f"\n== {model}: {len(ok)} câu, lỗi {len(errors)}; ${(tin * pin + tout * pout) / 1e6:.3f};"
          f" p50 {lat[len(lat) // 2] / 1000:.1f}s p95 {lat[int(len(lat) * 0.95) - 1] / 1000:.1f}s")
    print(f"{'nhóm':20}{'n':>4}{'behavior':>10}{'found':>7}{'cited':>7}{'filter':>8}{'leak':>6}{'tool':>6}")
    avg = lambda v: f"{sum(v) / len(v):.2f}" if v else "-"  # noqa: E731
    for g, s in sorted(stats.items(), key=lambda x: (x[0] != "ALL", x[0])):
        print(f"{g:20}{len(s['steps']):>4}{avg(s['behavior_ok']):>10}{avg(s['found']):>7}"
              f"{avg(s['cited']):>7}{avg(s['filtered']):>8}{sum(s['leak']):>6}{avg(s['steps']):>6}")
    for r in errors:
        print("  LỖI", r["qid"], r["error"])
    print(f"→ {path}")


if __name__ == "__main__":
    main()
