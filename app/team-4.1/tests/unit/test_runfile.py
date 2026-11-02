import json
import logging
from pathlib import Path

import pytest

from scripts.run_retrieval import main as run_retrieval_main
from src.core.config import RetrievalConfig, load_retrieval_config
from src.core.errors import RetrievalError
from src.domain.evaluation import RunRecord
from src.indexing.bm25 import BM25Index
from src.retrieval.bm25 import BM25Retriever
from src.retrieval.runfile import (
    load_chunks,
    load_questions,
    retrieval_config_hash,
    run_file_path,
    run_queries,
    write_run_file,
)

APP = Path(__file__).parents[2]
CONTRACT = APP / "tests" / "fixtures" / "contract"
SNAPSHOT = "snap-fixture-0001"


@pytest.fixture
def retriever() -> BM25Retriever:
    index = BM25Index()
    index.rebuild(load_chunks(CONTRACT / "chunks.jsonl"))
    return BM25Retriever(index)


@pytest.fixture
def questions():
    return load_questions(CONTRACT / "eval_questions.jsonl")


def test_load_base_yaml():
    config = load_retrieval_config(APP / "configs" / "base.yaml")
    assert config == RetrievalConfig(top_k=5, methods=["bm25", "dense", "hybrid_rrf"], rrf_k=60)
    assert config.candidates == 50


def test_unknown_retrieval_key_rejected(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("retrieval:\n  top_k: 5\n  rrf: 60\n", encoding="utf-8")
    with pytest.raises(ValueError, match="rrf"):
        load_retrieval_config(path)


def test_config_hash_is_stable_and_sensitive():
    base = RetrievalConfig()
    h = retrieval_config_hash(base, "openai/text-embedding-3-small")
    assert len(h) == 8 and int(h, 16) >= 0
    assert h == retrieval_config_hash(RetrievalConfig(), "openai/text-embedding-3-small")
    assert h != retrieval_config_hash(RetrievalConfig(rrf_k=30), "openai/text-embedding-3-small")
    assert h != retrieval_config_hash(base, "other/model")


def test_run_queries_one_record_per_question(retriever, questions):
    run = run_queries(retriever, questions, snapshot_id=SNAPSHOT, config_hash="a1b2c3d4", top_k=5)
    records = run.records
    assert run.failed_qids == []
    assert [r.qid for r in records] == [q.id for q in questions]
    assert all(r.method == "bm25" and r.snapshot_id == SNAPSHOT for r in records)
    assert all(r.latency_ms >= 0 and len(r.hits) <= 5 for r in records)


def test_hits_carry_evidence_units(retriever, questions):
    record = run_queries(
        retriever, questions[:1], snapshot_id=SNAPSHOT, config_hash="a1b2c3d4", top_k=5
    ).records[0]
    top = record.hits[0]
    assert top.rank == 1
    assert top.chunk_id.startswith(top.doc_id + "#")
    # Câu hỏi đèn áp suất lốp → evidence là trang 42 của manual
    assert "fx-vf8-2024-manual-vi@p42" in top.evidence_units


def test_snapshot_mismatch_logs_warning(retriever, questions, caplog):
    with caplog.at_level(logging.WARNING):
        run_queries(retriever, questions, snapshot_id="snap-khac", config_hash="x", top_k=5)
    assert "snap-fixture-0001" in caplog.text


def test_write_run_file_roundtrip(retriever, questions, tmp_path):
    records = run_queries(
        retriever, questions, snapshot_id=SNAPSHOT, config_hash="a1b2c3d4", top_k=5
    ).records
    path = run_file_path(tmp_path / "runs", SNAPSHOT, "bm25", "a1b2c3d4")
    assert path.name == "snap-fixture-0001__bm25__a1b2c3d4.jsonl"
    write_run_file(records, path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [RunRecord.model_validate_json(line) for line in lines] == records
    assert not path.with_suffix(".tmp").exists()


class FlakyRetriever:
    """Raise RetrievalError ở câu thứ `fail_at` (đếm từ 0), các câu khác chuyển xuống BM25."""

    def __init__(self, inner, fail_at: int) -> None:
        self._inner = inner
        self._fail_at = fail_at
        self._n = 0
        self.method = inner.method

    def search(self, query, top_k=5, filters=None):
        n, self._n = self._n, self._n + 1
        if n == self._fail_at:
            raise RetrievalError("429 hết retry")
        return self._inner.search(query, top_k=top_k, filters=filters)


def test_failed_question_skipped_and_reported(retriever, questions, caplog):
    with caplog.at_level(logging.ERROR):
        run = run_queries(
            FlakyRetriever(retriever, fail_at=1),
            questions,
            snapshot_id=SNAPSHOT,
            config_hash="a1b2c3d4",
            top_k=5,
        )
    assert run.failed_qids == [questions[1].id]
    assert [r.qid for r in run.records] == [questions[0].id, *[q.id for q in questions[2:]]]
    assert questions[1].id in caplog.text


def test_partial_run_file_path(tmp_path):
    path = run_file_path(tmp_path, SNAPSHOT, "dense", "a1b2c3d4", partial=True)
    assert path.name == "snap-fixture-0001__dense__a1b2c3d4.partial.jsonl"


def test_cli_bm25_without_api_key(tmp_path, capsys):
    code = run_retrieval_main(
        [
            "--chunks", str(CONTRACT / "chunks.jsonl"),
            "--questions", str(CONTRACT / "eval_questions.jsonl"),
            "--snapshot-id", SNAPSHOT,
            "--methods", "bm25",
            "--config", str(APP / "configs" / "base.yaml"),
            "--out-dir", str(tmp_path),
        ]
    )  # fmt: skip
    assert code == 0
    files = list(tmp_path.glob(f"{SNAPSHOT}__bm25__*.jsonl"))
    assert len(files) == 1
    rows = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3
    assert "bm25: 3 câu" in capsys.readouterr().out
