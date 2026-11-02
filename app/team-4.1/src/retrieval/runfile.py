"""Chạy bộ câu hỏi eval qua một retriever và ghi run file cho Evaluation (contract mục 7.3)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path

from src.core.config import RetrievalConfig
from src.domain.documents import Chunk
from src.domain.evaluation import EvalQuestion, RunHit, RunRecord
from src.domain.ports import Retriever

logger = logging.getLogger(__name__)


def load_chunks(path: Path) -> list[Chunk]:
    with path.open(encoding="utf-8") as f:
        return [Chunk.model_validate_json(line) for line in f if line.strip()]


def load_questions(path: Path) -> list[EvalQuestion]:
    with path.open(encoding="utf-8") as f:
        return [EvalQuestion.model_validate_json(line) for line in f if line.strip()]


def retrieval_config_hash(config: RetrievalConfig, embedding_model: str) -> str:
    """8 hex đầu của sha256(JSON config retrieval + model embedding, sort keys).

    Đổi top_k, rrf_k, candidates hoặc model embedding → hash mới → run file mới, không ghi đè.
    """
    payload = {
        "top_k": config.top_k,
        "rrf_k": config.rrf_k,
        "candidates": config.candidates,
        "embedding_model": embedding_model,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:8]


def run_queries(
    retriever: Retriever,
    questions: list[EvalQuestion],
    *,
    snapshot_id: str,
    config_hash: str,
    top_k: int,
) -> list[RunRecord]:
    """Mỗi câu hỏi một RunRecord, cả câu `abstain` (Evaluation tự loại khi tính Recall/MRR)."""
    mismatched = sorted({q.snapshot_id for q in questions} - {snapshot_id})
    if mismatched:
        logger.warning("câu hỏi gán snapshot %s, khác snapshot chạy %s", mismatched, snapshot_id)

    records = []
    for q in questions:
        start = time.perf_counter()
        results = retriever.search(q.question, top_k=top_k)
        latency_ms = round((time.perf_counter() - start) * 1000)
        hits = [
            RunHit(
                rank=r.rank,
                chunk_id=r.chunk.chunk_id,
                doc_id=r.chunk.doc_id,
                score=r.score,
                evidence_units=sorted(r.chunk.evidence_units()),
            )
            for r in results
        ]
        records.append(
            RunRecord(
                qid=q.id,
                method=retriever.method,
                snapshot_id=snapshot_id,
                config_hash=config_hash,
                hits=hits,
                latency_ms=latency_ms,
            )
        )
    return records


def run_file_path(out_dir: Path, snapshot_id: str, method: str, config_hash: str) -> Path:
    return out_dir / f"{snapshot_id}__{method}__{config_hash}.jsonl"


def write_run_file(records: list[RunRecord], path: Path) -> Path:
    """Ghi file tạm rồi đổi tên, để Evaluation không đọc phải file ghi dở."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(record.model_dump_json() + "\n")
    os.replace(tmp, path)
    return path
