"""Chạy và chấm bộ eval tuần 2. Chạy từ app/team-4.1:
    python ../../evals/team-4.1/w02/run_eval.py [--methods bm25,dense,hybrid_rrf] [--top-k 5]

Snapshot dựng trong RAM từ DB local (chỉ đọc), lấy các tài liệu đang có chunk của config hiện tại,
nên không cần `scripts.ingest --export-only`. Dense/hybrid cần vector đã build cho đúng các chunk này.

Chỉ số, mỗi câu chạy hai lần (có filter / không filter):
- unit@k: một hit nằm cùng trang/mục với evidence (cách chấm của team, lỏng vì một mục có thể 80 chunk).
- strict@k, MRR: hit cùng trang/mục VÀ chứa quote. need_all: phải đủ mọi evidence.
- leak: tỉ lệ hit của xe không được phép (model khác allowed_models và không phải tài liệu chung).
- abstain/clarify: in top hit để đọc tay; leak vẫn tính.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from sqlalchemy import text  # noqa: E402

from src.core.config import get_settings  # noqa: E402
from src.domain.documents import Chunk, SearchFilter  # noqa: E402
from src.retrieval.factory import load_retrievers  # noqa: E402
from src.retrieval.runfile import Snapshot, load_questions  # noqa: E402
from src.storage.db import make_engine  # noqa: E402

HERE = Path(__file__).parent


def norm(value):
    return re.sub(r"\s+", " ", value.replace("﻿", "")).strip()


def in_scope(questions, meta, scope):
    """`meta[id].scope`: `rag` (mặc định) hoặc `tool` (chỉ tool trả lời được, vd. showroom).

    Mặc định chấm RAG; `--scope all` chạy cả câu cần tool.
    """
    if scope == "all":
        return questions
    return [q for q in questions if meta[q.id].get("scope", "rag") == scope]


def load_db_snapshot(settings, config_hash):
    engine = make_engine(settings.database_url)
    with engine.connect() as conn:
        chunks = [
            Chunk.model_validate(dict(r))
            for r in conn.execute(
                text("select * from chunks where chunk_config_hash = :h order by doc_id, seq"),
                {"h": config_hash},
            ).mappings()
        ]
        doc_ids = sorted({c.doc_id for c in chunks})
        documents = {
            r["doc_id"]: {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
            for r in conn.execute(
                text("select * from documents where doc_id = any(:ids)"), {"ids": doc_ids}
            ).mappings()
        }
    engine.dispose()
    return Snapshot(snapshot_id=f"db-{config_hash}", chunks=chunks, documents=documents)


class CachedReranker:
    """Bọc reranker của app (src/retrieval/rerank.py) bằng cache theo (model, query, chunk_id)
    trong runs/ để chạy lại eval không tốn phí. Lỗi rerank đổi thành RuntimeError để
    RerankingRetriever không âm thầm dùng thứ tự gốc trong eval."""

    def __init__(self, inner, cache_path):
        self.inner, self.model, self.cache_path = inner, inner.model, cache_path
        self.cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    @property
    def cost(self):
        return self.inner._client.cost

    def score(self, query, chunks):
        from src.core.errors import RetrievalError

        keys = [f"{self.model}|{query}|{c.chunk_id}" for c in chunks]
        todo = [i for i, k in enumerate(keys) if k not in self.cache]
        if todo:
            try:
                values = self.inner.score(query, [chunks[i] for i in todo])
            except RetrievalError as e:
                raise RuntimeError(f"rerank lỗi: {e}") from e
            for i, value in zip(todo, values):
                self.cache[keys[i]] = value
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        return [self.cache[k] for k in keys]


def make_reranker(base, api_key, name, candidates):
    """name: "jev" hoặc id model rerank trên OpenRouter (vd. mongodb/rerank-3) → RerankingRetriever."""
    from src.core.config import RerankConfig, Settings
    from src.retrieval.rerank import RerankingRetriever
    from src.retrieval.rerank import make_reranker as make_app_reranker

    config = (RerankConfig(backend="jev", model="typesafe/jev-1.14", candidates=candidates)
              if name == "jev" else RerankConfig(model=name, candidates=candidates))
    inner = make_app_reranker(Settings(_env_file=None, openrouter_api_key=api_key), config)
    cache = HERE / "runs" / ("jev-cache.json" if name == "jev" else f"rerank-cache-{name.replace('/', '_')}.json")
    return RerankingRetriever(base, CachedReranker(inner, cache), candidates)


def rerank_tag(name, candidates):
    return f"+jev{candidates}" if name == "jev" else f"+{name.split('/')[-1]}x{candidates}"


def judge(question, info, hits, documents):
    evidence = question.evidence
    found = []
    for e in evidence:
        unit, quote = e.unit(), norm(e.quote or "")
        unit_rank = next((i for i, h in enumerate(hits, 1) if unit in h.chunk.evidence_units()), None)
        strict_rank = next(
            (i for i, h in enumerate(hits, 1)
             if unit in h.chunk.evidence_units() and quote in norm(h.chunk.text)),
            None,
        )
        found.append((unit_rank, strict_rank))
    allowed = set(info["allowed_models"] or [])
    leak = sum(
        1 for h in hits
        if documents.get(h.chunk.doc_id, {}).get("model") not in (None, *allowed)
    )
    if not evidence:
        return {"leak": leak, "n": len(hits)}
    pick = all if info["need_all"] else any
    groups = info.get("evidence_groups") or [[i] for i in range(len(evidence))]

    def best(k):  # hạng tốt nhất của mỗi nhóm theo cách chấm k (0: unit, 1: strict)
        return [min((found[i][k] for i in g if found[i][k]), default=None) for g in groups]

    unit_g, strict_g = best(0), best(1)
    ok = pick(r is not None for r in strict_g)
    ranks = [r for r in strict_g if r]
    return {
        "unit": pick(r is not None for r in unit_g),
        "strict": ok,
        "rr": (1 / (max(ranks) if info["need_all"] else min(ranks))) if ok else 0.0,
        "leak": leak,
        "n": len(hits),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--methods", default="bm25")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--config-hash", default="211ee764")
    parser.add_argument("--rerank-jev", type=int, metavar="N", help="rerank N ứng viên đầu bằng Jev")
    parser.add_argument("--reranker", default="jev", help="jev hoặc id model rerank (vd. mongodb/rerank-3)")
    parser.add_argument("--scope", default="rag", choices=["rag", "tool", "all"])
    args = parser.parse_args()
    settings = get_settings()
    snapshot = load_db_snapshot(settings, args.config_hash)
    meta = json.loads((HERE / "meta.json").read_text(encoding="utf-8"))
    questions = in_scope(load_questions(HERE / "cases.jsonl"), meta, args.scope)
    methods = args.methods.split(",")
    print(f"{snapshot.snapshot_id}: {len(snapshot.chunks)} chunk, {len(snapshot.documents)} tài liệu, top_k={args.top_k}")
    print(f"scope={args.scope}: {len(questions)} câu")
    out_dir = HERE / "runs"
    out_dir.mkdir(exist_ok=True)
    with load_retrievers(settings, snapshot=snapshot, methods=methods) as retrievers:
        runners = {m: retrievers[m] for m in methods}
        if args.rerank_jev:
            key = settings.openrouter_api_key.get_secret_value()
            runners = {m + rerank_tag(args.reranker, args.rerank_jev): make_reranker(retrievers[m], key, args.reranker, args.rerank_jev) for m in methods}
        for method, runner in runners.items():
            records = []
            for mode in ("filter", "nofilter"):
                stats = collections.defaultdict(lambda: collections.defaultdict(list))
                for q in questions:
                    info = meta[q.id]
                    flt = SearchFilter(**info["filter"]) if mode == "filter" and info["filter"] else None
                    hits = runner.search(q.question, top_k=args.top_k, filters=flt)
                    res = judge(q, info, hits, snapshot.documents)
                    records.append({"qid": q.id, "mode": mode, "group": info["group"], **res,
                                    "hits": [[h.chunk.chunk_id, round(h.score, 4)] for h in hits]})
                    for key in (info["group"], "ALL"):
                        for metric, value in res.items():
                            stats[key][metric].append(value)
                print(f"\n== {method} / {mode}")
                print(f"{'nhóm':20}{'n':>4}{'unit@k':>8}{'strict@k':>10}{'MRR':>7}{'leak':>8}")
                for group, s in stats.items():
                    n = len(s["leak"])
                    hits_total = sum(s["n"]) or 1
                    row = f"{group:20}{n:>4}"
                    if s["strict"]:
                        row += f"{sum(s['unit']) / len(s['unit']):>8.2f}{sum(s['strict']) / len(s['strict']):>10.2f}{sum(s['rr']) / len(s['rr']):>7.2f}"
                    else:
                        row += f"{'-':>8}{'-':>10}{'-':>7}"
                    row += f"{sum(s['leak']) / hits_total:>8.0%}"
                    print(row)
            path = out_dir / f"{snapshot.snapshot_id}__{method}__k{args.top_k}.jsonl"
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
            print(f"→ {path}")
            if hasattr(runner, "reranker"):
                print(f"chi phí rerank lượt này: ${runner.reranker.cost:.4f}")


if __name__ == "__main__":
    main()
