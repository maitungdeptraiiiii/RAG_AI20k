"""Opt-in BigMed integration; accuracy is measured separately by evaluate_pii."""
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from rag.quality.pii import MaskState, mask_text
from rag.quality.pii_detection import LABELS

MODEL = os.environ.get("PII_TEST_BIGMED_DIR", "")
pytestmark = pytest.mark.skipif(not MODEL, reason="Set PII_TEST_BIGMED_DIR to the pinned local checkpoint")


def test_bigmed_local_cuda_inference_and_masking(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("BigMed local inference attempted network access")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    for key, value in {"BACKEND": "hybrid", "MODEL_DIR": MODEL, "DEVICE": "cuda",
                       "DTYPE": "float16", "ENTITY_POLICY": "all"}.items():
        monkeypatch.setenv("PII_"+key, value)
    state = MaskState(prefix="USER_")
    text = "Email: an@example.test; IP: 192.168.1.10"
    result = mask_text(text, state=state)
    assert "an@example.test" not in result.masked_text
    assert "192.168.1.10" not in result.masked_text
    assert result.safe_findings and state.unmask(result.masked_text) == text
    assert "ip_address" in state.counts
    # Actual RAG query/history preparation, before condense/retrieval or egress.
    from rag.pipeline import RAGPipeline
    captured = {}
    def condense(query, *, history):
        captured.update(query=query, history=history)
        return query
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.mask_queries = True
    pipeline.condenser = SimpleNamespace(condense=condense)
    query_state = pipeline.new_query_mask_state()
    safe_query, _ = pipeline._prepare_query(text, [{"query": text, "answer": text}], query_state)
    for private in ("an@example.test", "192.168.1.10"):
        assert private not in json.dumps(captured)
        assert private not in safe_query
    assert query_state.unmask(safe_query) == text
    # Actual ingestion masking also handles the new IP kind.
    from rag.quality.apply import mask_pages
    from rag.schema import Page
    pages, findings = mask_pages([Page("synthetic", "example.txt", 1, text)])
    assert "192.168.1.10" not in pages[0].text
    assert any(f.entity_type == "ip_address" for f in findings)


def test_pinned_bigmed_has_54_supported_entity_labels():
    cfg = json.loads((Path(MODEL) / "config.json").read_text(encoding="utf-8"))
    labels = {s[2:] for s in cfg["id2label"].values() if s != "O"}
    assert cfg["model_type"] == "xlm-roberta"
    assert len(labels) == 54 and labels <= LABELS.keys()


def test_bigmed_raw_candidates_match_offline_reference(monkeypatch):
    """Use the pinned BigMed checkpoint, never the unrelated ELECTRA fixture."""
    import importlib.util
    from rag.quality.pii_detection import PIIConfig, fingerprint, get_model_detector
    def forbidden(*args, **kwargs):
        pytest.fail('BigMed raw inference attempted network access')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket.socket, 'connect_ex', forbidden)
    monkeypatch.setenv('HF_HUB_OFFLINE', '1')
    monkeypatch.setenv('TRANSFORMERS_OFFLINE', '1')
    folder = Path(MODEL)
    assert folder.is_absolute()
    runners = Path(__file__).resolve().parents[3] / 'evals/team-4.2/runners'
    monkeypatch.syspath_prepend(str(runners))
    spec = importlib.util.spec_from_file_location('pii_p1_raw_reference', runners / 'evaluate_pii_v2.py')
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    cfg = PIIConfig(backend='model', model_dir=MODEL, device='cuda', dtype='float16',
                    threshold=.5, max_tokens=64, overlap=16, entity_policy='legal')
    detector = get_model_detector(cfg)
    before = fingerprint(cfg)
    # Forces overflow and a sensitive tail; no dataset rows or real PII are used.
    text = ('This is a synthetic neutral sentence. ' * 30) + 'Email: an@example.test; IP: 192.168.1.10'
    raw = detector.detect_entities(text)
    expected, windows = reference.raw_inference(detector, text)
    assert windows > 1 and raw
    actual = [(c.start, c.end, c.raw_label, c.score) for c in raw if c.score >= .5]
    wanted = [(c['start'], c['end'], c['label'], c['score']) for c in expected]
    assert actual == wanted
    assert all(c.evidence == ('model_softmax',) for c in raw)
    assert fingerprint(cfg) == before
