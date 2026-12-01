"""Model wiring tests with independent fake detector; no inference service calls."""
from dataclasses import replace
from datetime import date
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rag.quality import pii, pii_detection
from rag.quality.pii_detection import PIISpan, PIIUnavailable

NAME = "Nguyễn Văn An"


@pytest.fixture
def hybrid(monkeypatch):
    monkeypatch.setenv("PII_BACKEND", "hybrid")
    monkeypatch.setenv("PII_MODEL_DIR", "fake-local")
    monkeypatch.setattr(pii_detection, "fingerprint", lambda c=None: hashlib.sha256(
        str(pii_detection.PIIConfig.from_env().threshold).encode()).hexdigest())
    def detect(text, cfg):
        return [PIISpan(m, m+len(NAME), "name", .99, "model")
                for m in range(len(text)) if text.startswith(NAME, m)]
    monkeypatch.setattr(pii, "model_spans", detect)


def test_transport_sanitizes_input_output_and_cache(hybrid):
    from rag.generate.llm import LLMCache, OpenAIChatLLM
    seen = []
    def create(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=f"Liên hệ {NAME}"))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    cache = LLMCache()
    llm = OpenAIChatLLM(client=client, retry_on=(), cache=cache)
    answer = llm.complete("Trả lời từ tài liệu", f"Tôi là {NAME}")
    assert NAME not in answer and "SAFE_NAME_1" in answer
    assert NAME not in json.dumps(seen, ensure_ascii=False)
    assert NAME not in str(cache._conn.execute("SELECT text FROM completions").fetchall())
    assert llm.complete("Trả lời từ tài liệu", f"Tôi là {NAME}") == answer
    assert len(seen) == 1
    assert list(llm.stream("Trả lời từ tài liệu", f"Tôi là {NAME}")) == [answer]


def test_broken_detector_blocks_request_before_external_call(hybrid, monkeypatch):
    from rag.generate.llm import OpenAIChatLLM
    def fail(*args):
        raise PIIUnavailable()
    monkeypatch.setattr(pii, "model_spans", fail)
    client = SimpleNamespace(chat=None)
    with pytest.raises(PIIUnavailable):
        OpenAIChatLLM(client=client).complete("system", f"Tôi là {NAME}")


def test_policy_change_does_not_reuse_old_cache(hybrid, monkeypatch):
    from rag.generate.llm import LLMCache
    from rag.index.embedder import EmbeddingCache
    before = (LLMCache.key("m", 0, []), EmbeddingCache.key("m", "safe"))
    monkeypatch.setenv("PII_THRESHOLD", ".8")
    after = (LLMCache.key("m", 0, []), EmbeddingCache.key("m", "safe"))
    assert all(a != b for a, b in zip(before, after))


def test_both_embedding_providers_mask_before_cache_or_request(hybrid):
    from rag.index.embedder import OpenAIEmbedder, JinaEmbedder
    seen = []
    def create(**kw):
        seen.extend(kw["input"])
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1., 0.])])
    client = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    assert OpenAIEmbedder(dim=2, client=client, retry_on=()).embed([f"Tôi là {NAME}"]) == [[1., 0.]]
    def post(url, payload, key, timeout):
        seen.extend(payload["input"])
        return {"data": [{"index": 0, "embedding": [1., 0.]}]}
    JinaEmbedder(dim=2, api_key="fake", post=post).embed([f"Tôi là {NAME}"])
    assert len(seen) == 2 and all(NAME not in t for t in seen)


def test_rerank_input_is_safe_and_pii_errors_never_fall_back(hybrid):
    from rag.retrieve.rerank import JevReranker, FallbackReranker
    from rag.schema import Chunk
    c = Chunk("c", "d", "source", None, None, NAME, NAME)
    assert NAME not in JevReranker.build_state(NAME, c)
    class Broken:
        name = "test"
        def rerank(self, *args):
            raise PIIUnavailable()
    with pytest.raises(PIIUnavailable):
        FallbackReranker(Broken()).rerank("q", [], {}, 1)


def test_json_freeform_keys_are_masked(hybrid):
    from rag.contracts.llm_json import mask_payload, unmask_payload
    state = pii.MaskState(prefix="HD_")
    payload = {NAME: {"note": NAME}}
    masked = mask_payload(payload, state)
    assert NAME not in json.dumps(masked, ensure_ascii=False)
    assert unmask_payload(masked, state) == payload


def test_private_cloud_ocr_is_stopped_before_transport():
    from rag.ingest.ocr import OCRError, private_ocr
    class Cloud:
        def ocr_image(self, image):
            pytest.fail("Private image reached cloud")
    with pytest.raises(OCRError, match="nội bộ"):
        private_ocr(Cloud()).ocr_image(object())
    class Local(Cloud):
        is_local = True
    engine = Local()
    assert private_ocr(engine) is engine


def test_versioned_index_sanitizes_derived_text_and_keeps_raw(hybrid, monkeypatch, tmp_path):
    import rag.temporal.index as mod
    from rag.index.embedder import HashEmbedder
    from rag.legal.chunks import VersionedChunk
    source = tmp_path / "raw.txt"
    source.write_text(NAME, encoding="utf-8")
    vc = VersionedChunk("c1", "luat:test", "d1", "Điều 1", f"Liên hệ {NAME}", date(2020, 1, 1),
                        None, "verified", (), (), (), "b1")
    doc = SimpleNamespace(is_consolidated=False, document_key="luat:test", title=f"Văn bản {NAME}", raw_text_path=str(source))
    store = SimpleNamespace(documents=lambda: [doc], latest_build=lambda k: SimpleNamespace(build_id="b1"))
    monkeypatch.setattr(mod, "export_chunks", lambda *a: [vc])
    index = mod.VersionedIndex(store, HashEmbedder(dim=8))
    index.build()
    safe = next(iter(index.chunks.values()))
    assert NAME not in safe.text and ":pii:" in safe.chunk_id
    assert safe.valid_from == vc.valid_from and safe.article_id == vc.article_id
    assert source.read_text(encoding="utf-8") == NAME
    assert not index.stale()
    monkeypatch.setenv("PII_THRESHOLD", ".9")
    assert index.stale()


def test_hybrid_supplemental_fields_and_legal_negatives(hybrid):
    result = pii.mask_text("Ngày sinh: 12/03/1990; hộ chiếu B0123456; mã BHXH 7900000001; Địa chỉ: 25 Đường Hoa Giả Lập.")
    assert {s.entity_type for s in result.safe_findings} >= {"dob", "passport", "insurance", "address"}
    legal = "Luật 45/2019/QH14 có hiệu lực 01/07/2026. Mức phạt 84.000.000 đồng tại Hà Nội."
    assert pii.mask_text(legal).masked_text == legal


def test_direct_agent_entry_masks_query_and_history_before_condense(hybrid, monkeypatch):
    from rag.agent import AgentPipeline
    from rag.agent.contracts import ModelGateway, OutputError
    from rag.retrieve.context import ContextConfig
    from rag.schema import Chunk
    seen = []
    def capture(self, stage, system, payload, **kwargs):
        seen.append(payload)
        raise OutputError("Stop after inspecting input")
    monkeypatch.setattr(ModelGateway, "json", capture)
    chunk = Chunk("c", "d", "source", None, None, "Điều 1", "Điều 1. Nội dung")
    retriever = SimpleNamespace(capture_snapshot=lambda: (1, {"c": chunk}))
    baseline = SimpleNamespace(llm=SimpleNamespace(model_id="fake"), retriever=retriever,
                               condenser=SimpleNamespace(llm=SimpleNamespace(model_id="fake")),
                               context_config=ContextConfig(fixed_k=1), top_k=1)
    # Failure finalization may produce an abstention; neither error nor trace may contain raw input.
    trace = AgentPipeline(baseline).ask_debug(f"Tôi là {NAME}", history=[{"query": NAME, "answer": "Liên hệ 0912345678"}])
    assert seen and NAME not in json.dumps(seen, ensure_ascii=False)
    assert "0912345678" not in json.dumps(seen, ensure_ascii=False)
    assert NAME not in str(trace.agent)


def test_api_returns_safe_503_when_model_is_unavailable(monkeypatch, tmp_path):
    import sys
    from tests.auth_helpers import login_client
    ui = Path(__file__).resolve().parents[1] / "ui"
    monkeypatch.syspath_prepend(str(ui))
    import server
    def unavailable(*args):
        raise PIIUnavailable()
    monkeypatch.setattr(server, "_sync_chat", unavailable)
    response = login_client(server.app, "user", tmp_path, monkeypatch).post("/api/chat", json={"query": NAME})
    assert response.status_code == 503 and response.json()["code"] == "pii_unavailable"
    assert NAME not in response.text


def test_legal_graph_keeps_reference_offsets_after_masking(hybrid, tmp_path):
    import importlib.util
    # Read the established legal fixture helper without depending on a globally
    # installed package called "tests".
    helper = Path(__file__).with_name("test_legal_service.py")
    spec = importlib.util.spec_from_file_location("pii_legal_fixture", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from rag.legal.graph.build import build_legal_graph, validate
    from rag.legal.models import LegalDocument
    from rag.legal.store import LegalStore
    from rag.legal.service import LegalService
    from datetime import datetime, timezone
    # Include PII before a reference so changing text length actually shifts it.
    raw = f"Điều 1. Liên hệ\nHọ và tên: {NAME}; xem Điều 2 của Luật này.\nĐiều 2. Phạm vi\nNgười lao động có quyền."
    path = tmp_path / "law.txt"
    path.write_text(raw, encoding="utf-8")
    now = datetime(2026, 11, 14, tzinfo=timezone.utc)
    store = LegalStore(tmp_path / "store.sqlite")
    # Reuse the fixture's known-good document metadata and replace only raw path/key.
    service = module.make_service(tmp_path / "fixture")
    doc = service.store.documents()[0]
    doc = replace(doc, raw_text_path=str(path), title="Luật minh họa", document_key="luat:1/2020/QH14", doc_number="1/2020/QH14")
    store.upsert_document(doc)
    svc = LegalService(store, now=lambda: now)
    svc.build_all()
    graph = build_legal_graph(store, snapshot_id="synthetic-pii-test")
    assert graph.report["pii_fingerprint"]
    assert NAME not in json.dumps([n.props for n in graph.nodes], ensure_ascii=False)
    assert not [e for e in validate(graph, store) if e.startswith("ref_raw_mismatch")]
    refs = [e for e in graph.edges if e.type == "REFERS_TO"]
    assert refs and any(e.props["offset"] != e.props["source_offset"] for e in refs)
    assert path.read_text(encoding="utf-8") == raw


def test_table_freeform_metadata_is_masked(hybrid):
    from rag.ingest.tables import ParsedTable, mask_table
    t = ParsedTable((("Nội dung",),), (("ok",),), (), f"{NAME}.xlsx", sheet=NAME)
    safe, _ = mask_table(t)
    assert NAME not in safe.source_name and NAME not in safe.sheet


def test_iso_birthdate_is_private_but_contract_dates_are_preserved(hybrid):
    assert pii.mask_text("Ngày sinh: 1990-03-12").masked_text == "Ngày sinh: [DOB_1]"
    legal = "Hợp đồng ký ngày 2023-01-01; luật có hiệu lực 2026-07-01."
    assert pii.mask_text(legal).masked_text == legal
