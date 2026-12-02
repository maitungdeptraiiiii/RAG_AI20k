"""Đường luật không còn BM25 (chỉ mục, cổng truy xuất, agent, server); đường tài liệu thường vẫn giữ BM25."""

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from rag.agent.contracts import Budget, ModelGateway
from rag.agent.temporal import TemporalScopeFactory
from rag.config import Settings
from rag.index.bm25_index import BM25Index
from rag.index.embedder import HashEmbedder
from rag.legal.store import LegalStore
from rag.schema import Chunk
from rag.temporal import index as index_mod
from rag.temporal.index import VersionedIndex
from rag.temporal.qa import TemporalQA
from rag.watch.gates import Probe, run_probes
from tests.test_agent import build_agent
from tests.test_dated_agent_e2e import DatedModel
from tests.test_temporal_index import realestate_service
from tests.test_temporal_qa import FIRM, FakeLLM, LEGACY_MAP, NOW

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
import server  # noqa: E402

Q = "Ký hợp đồng mua nhà ngày 15/06/2023, điều kiện làm chủ đầu tư dự án nhà ở thương mại là gì?"


@pytest.fixture
def no_bm25(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("BM25 được gọi trên đường luật")

    monkeypatch.setattr(BM25Index, "build", boom)
    monkeypatch.setattr(BM25Index, "search", boom)


@pytest.fixture
def law(tmp_path):
    svc = realestate_service(tmp_path)
    index = VersionedIndex(svc.store, HashEmbedder(dim=64))
    return svc, index


def test_versioned_index_has_no_bm25_import():
    assert not hasattr(index_mod, "BM25Index")


def test_versioned_index_requires_embedder(tmp_path):
    with pytest.raises(ValueError, match="cần embedder"):
        VersionedIndex(LegalStore(tmp_path / "c.sqlite"))
    VersionedIndex(LegalStore(tmp_path / "d.sqlite"), HashEmbedder(dim=8))


def test_versioned_index_build_and_search(no_bm25, law):
    _, index = law
    assert index.build() > 0
    d = date(2023, 6, 15)
    assert index.search("điều kiện làm chủ đầu tư", d, d, k=3)


def test_temporal_qa_ask_with_legacy_search_none(no_bm25, law, tmp_path):
    svc, index = law
    index.build()
    llm = FakeLLM(FIRM)
    r = TemporalQA(svc, index, llm, legacy_search=None, legacy_map=LEGACY_MAP, now=lambda: NOW).ask(Q)
    assert r.items and llm.answer_calls


def test_probe_gate_uses_dense(no_bm25, law):
    _, index = law
    index.build()
    d = date(2023, 6, 15)
    probes = [Probe("p", "điều kiện làm chủ đầu tư", d, "x#d1", ("x",))]
    out = run_probes(index, probes, 3)
    assert out["p"]["top"] and out["p"]["hit"] is False


def test_temporal_agent_retriever_has_no_bm25_arm(no_bm25, law, monkeypatch):
    svc, index = law
    index.build()
    # `capture_state` đã không còn trên VersionedIndex từ trước (TemporalScope là mã chưa được nối): giả lập phần ghim
    monkeypatch.setattr(VersionedIndex, "capture_state", lambda self: self._state, raising=False)
    model = DatedModel()
    base, _ = build_agent(model)
    qa = TemporalQA(svc, index, model, now=lambda: NOW)
    factory = TemporalScopeFactory(base.baseline, qa, None, base.config)
    scope = factory(Q, ModelGateway(model, Budget(base.config)))
    assert scope.retrieval_mode == "dense"
    assert scope.retriever.arms["bm25"].search("điều kiện", 5) == []
    hits = scope.retriever.arms["dense"].search("điều kiện làm chủ đầu tư", 5)
    assert hits and all(h.chunk_id in scope.retriever._chunks for h in hits)      # dense khóa theo nội dung phải mở ra chunk_id


def test_runtime_factory_has_no_bm25_fallback(no_bm25, monkeypatch, tmp_path):
    from rag.legal.snapshots import SnapshotManager

    settings = Settings(data_dir=tmp_path)
    monkeypatch.setattr(server, "get_pipeline", lambda: (NS(llm=None, retriever=None), settings))

    def broken(_settings):
        raise RuntimeError("embed hết quota")

    monkeypatch.setattr(server, "_shared_legal_dense", broken)
    snaps = SnapshotManager(tmp_path / "legal")
    make_runtime = server.make_legal_runtime_factory(snaps)
    with pytest.raises(RuntimeError, match="embed hết quota"):
        make_runtime(snaps.current().snapshot_id)


def test_document_pipeline_bm25_untouched():
    idx = BM25Index()
    idx.build([Chunk("c1", "d", "t", None, None, "s", "hợp đồng thuê nhà")])
    assert idx.search("thuê nhà", 1)
