"""CLI: chạy bộ câu hỏi eval qua bm25 / dense / hybrid_rrf, ghi mỗi method một run file.

Chạy từ app/team-4.1 (dense và hybrid_rrf cần OPENROUTER_API_KEY trong .env):
    python -m scripts.run_retrieval \
        --chunks ../../data/team-4.1/processed/chunks.jsonl \
        --questions ../../evals/team-4.1/datasets/<snapshot_id>.jsonl \
        --snapshot-id <snapshot_id>

    # Chỉ BM25, không cần API key:
    python -m scripts.run_retrieval --chunks ... --questions ... --snapshot-id ... --methods bm25
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from src.core.config import get_settings, load_retrieval_config
from src.domain.ports import Retriever
from src.indexing.bm25 import BM25Index
from src.indexing.vector import VectorIndexer
from src.indexing.vector_store import InMemoryVectorStore
from src.retrieval.bm25 import BM25Retriever
from src.retrieval.dense import DenseRetriever
from src.retrieval.embedder import CachingEmbedder, OpenRouterEmbedder
from src.retrieval.hybrid import HybridRRFRetriever
from src.retrieval.runfile import (
    load_chunks,
    load_questions,
    retrieval_config_hash,
    run_file_path,
    run_queries,
    write_run_file,
)

DEFAULT_OUT_DIR = Path("../../evals/team-4.1/results/runs")


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chunks", type=Path, required=True, help="File chunks.jsonl")
    parser.add_argument("--questions", type=Path, required=True, help="Dataset EvalQuestion")
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument(
        "--methods", nargs="+", choices=["bm25", "dense", "hybrid_rrf"], help="Mặc định theo config"
    )
    parser.add_argument("--config", type=Path, default=settings.config_path)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--embeddings-cache",
        type=Path,
        default=settings.data_dir / "indexes" / "embeddings.npz",
        help="File .npz lưu embedding; chạy lại không gọi API cho chunk đã embed",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = load_retrieval_config(args.config)
    methods = args.methods or config.methods
    chunks = load_chunks(args.chunks)
    questions = load_questions(args.questions)
    config_hash = retrieval_config_hash(config, settings.embedding_model)
    print(f"{len(chunks)} chunk, {len(questions)} câu hỏi, config_hash={config_hash}")

    retrievers: dict[str, Retriever] = {}
    index = BM25Index()
    index.rebuild(chunks)
    retrievers["bm25"] = BM25Retriever(index)

    if {"dense", "hybrid_rrf"} & set(methods):
        api_key = settings.openrouter_api_key
        if api_key is None or not api_key.get_secret_value():
            print("dense/hybrid_rrf cần OPENROUTER_API_KEY trong .env", file=sys.stderr)
            return 1
        embedder = CachingEmbedder(
            OpenRouterEmbedder(
                api_key=api_key.get_secret_value(),
                model_name=settings.embedding_model,
                dim=settings.embedding_dim,
                base_url=settings.embedding_base_url,
            )
        )
        cache = args.embeddings_cache
        store = InMemoryVectorStore.load(cache) if cache.exists() else InMemoryVectorStore()
        # Cache có thể còn chunk của lần chạy trước (chunk config cũ, doc đã xóa)
        store.retain(embedder.model_name, {c.chunk_id for c in chunks})
        VectorIndexer(embedder, store).index(chunks)
        store.save(cache)
        retrievers["dense"] = DenseRetriever(embedder, store)
        retrievers["hybrid_rrf"] = HybridRRFRetriever(
            [retrievers["bm25"], retrievers["dense"]],
            rrf_k=config.rrf_k,
            candidates=config.candidates,
        )

    exit_code = 0
    for method in methods:
        run = run_queries(
            retrievers[method],
            questions,
            snapshot_id=args.snapshot_id,
            config_hash=config_hash,
            top_k=config.top_k,
        )
        partial = bool(run.failed_qids)
        path = run_file_path(args.out_dir, args.snapshot_id, method, config_hash, partial=partial)
        write_run_file(run.records, path)
        print(f"{method}: {len(run.records)} câu → {path}")
        if partial:
            exit_code = 1
            print(f"{method}: {len(run.failed_qids)} câu lỗi: {run.failed_qids}", file=sys.stderr)
        else:
            # Lần chạy đủ câu thay cho file partial cũ (nếu có) của cùng config
            stale = run_file_path(args.out_dir, args.snapshot_id, method, config_hash, partial=True)
            stale.unlink(missing_ok=True)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
