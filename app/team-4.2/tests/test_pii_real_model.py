"""Opt-in tests of real local checkpoints; artifacts are provisioned separately."""
import os
from pathlib import Path
import socket

import pytest

from rag.quality.pii_detection import PIIConfig, LocalModelDetector

MODEL = os.environ.get("PII_TEST_MODEL_DIR", "")


@pytest.mark.skipif(not MODEL, reason="Set PII_TEST_MODEL_DIR to a provisioned local checkpoint")
def test_real_checkpoint_inference_makes_no_network_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Local inference attempted a network connection")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    config = PIIConfig(backend="model", model_dir=MODEL,
                       device=os.environ.get("PII_TEST_DEVICE", "cpu"),
                       dtype=os.environ.get("PII_TEST_DTYPE", "float32"))
    detector = LocalModelDetector(config)
    text = "Tôi là Nguyễn Văn An, cần tư vấn về hợp đồng lao động."
    result = detector.detect(text)
    assert any(s.kind == "name" and text[s.start:s.end] == "Nguyễn Văn An" for s in result)
    first_model = detector._model
    detector.detect(text)
    assert detector._model is first_model


@pytest.mark.skipif(not MODEL, reason="Set PII_TEST_MODEL_DIR to a provisioned local checkpoint")
def test_real_checkpoint_masks_name_at_tail_of_long_text():
    detector = LocalModelDetector(PIIConfig(backend="model", model_dir=MODEL,
        device=os.environ.get("PII_TEST_DEVICE", "cpu"), dtype=os.environ.get("PII_TEST_DTYPE", "float32")))
    text = "Điều 1. Người lao động có quyền được trả lương đầy đủ. " * 80
    text += "Tôi là Nguyễn Văn An, đề nghị hỗ trợ."
    assert any(s.kind == "name" and text[s.start:s.end] == "Nguyễn Văn An" for s in detector.detect(text))
