"""Behavior tests for model boundaries; no download or GPU needed."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace
import unicodedata

import pytest

from rag.quality import pii
from rag.quality.pii_detection import (PIIConfig, PIISpan, PIIUnavailable, LocalModelDetector,
                                       decode_bio, fingerprint, merge_spans, sha256_file, verify_manifest)


@pytest.mark.parametrize("kwargs", [
    {"backend": "unknown"}, {"backend": "hybrid"}, {"threshold": float("nan")},
    {"threshold": 0}, {"max_tokens": 16}, {"overlap": 254},
    {"dtype": "float16"}, {"device": "remote"}, {"queue_timeout": float("inf")},
])
def test_invalid_config_rejected(kwargs):
    with pytest.raises(ValueError):
        PIIConfig(**kwargs)


def sealed_model(tmp_path):
    for name in ("config.json", "tokenizer.json", "model.safetensors"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    manifest = {"format": 1, "repo": "test/model", "revision": "a" * 40,
                "files": {p.name: sha256_file(p) for p in tmp_path.iterdir()}}
    (tmp_path / "pii-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def test_manifest_checks_weights_config_and_additional_files(tmp_path):
    folder = sealed_model(tmp_path)
    assert verify_manifest(folder)["repo"] == "test/model"
    (folder / "unreviewed.py").write_text("raise RuntimeError()")
    with pytest.raises(PIIUnavailable):
        verify_manifest(folder)
    (folder / "unreviewed.py").unlink()
    (folder / "tokenizer.json").write_text("changed")
    with pytest.raises(PIIUnavailable):
        verify_manifest(folder)


def test_fingerprint_changes_policy_and_preserves_path_independence(tmp_path):
    folder = sealed_model(tmp_path)
    a = PIIConfig(backend="hybrid", model_dir=str(folder))
    b = PIIConfig(backend="hybrid", model_dir=str(folder), threshold=0.7)
    assert fingerprint(a) == fingerprint(a) != fingerprint(b)
    assert fingerprint(PIIConfig()) == "regex-v1"


def test_missing_local_model_never_downloads_or_silently_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("PII_BACKEND", "hybrid")
    monkeypatch.setenv("PII_MODEL_DIR", str(tmp_path / "missing"))
    with pytest.raises(PIIUnavailable) as exc:
        pii.mask_text("Họ và tên: Nguyễn Văn An")
    assert "Nguyễn" not in str(exc.value) and exc.value.__cause__ is None


def test_transitive_overlaps_keep_entire_sensitive_suffix():
    text = "abcdefghijklmnopqrst"
    spans = [PIISpan(0, 5, "email"), PIISpan(3, 10, "name", source="model"), PIISpan(9, 18, "address", source="model")]
    assert merge_spans(text, spans) == [PIISpan(0, 18, "email")]


@pytest.mark.parametrize("span", [PIISpan(-1, 4, "name"), PIISpan(0, 100, "name"),
                                        PIISpan(0, 2, "money"), PIISpan(0, 2, "name", float("nan"))])
def test_bad_model_offsets_and_labels_fail_closed(span):
    with pytest.raises(PIIUnavailable):
        merge_spans("abc", [span])


def test_hybrid_merges_model_and_rules_without_remasking_tokens(monkeypatch):
    monkeypatch.setenv("PII_BACKEND", "hybrid")
    monkeypatch.setenv("PII_MODEL_DIR", "fake-local")
    inputs = []
    def predict(text, cfg):
        inputs.append(text)
        name = "Nguyễn Văn An"
        return [PIISpan(text.index(name), text.index(name)+len(name), "name", .9, "model")] if name in text else []
    monkeypatch.setattr(pii, "model_spans", predict)
    state = pii.MaskState(prefix="USER_")
    text = "Tôi là Nguyễn Văn An, email an@example.test."
    result = pii.mask_text(text, state=state)
    assert result.masked_text == "Tôi là [USER_NAME_1], email [USER_EMAIL_1]."
    assert pii.mask_text(result.masked_text, state=state).masked_text == result.masked_text
    assert "USER_NAME" not in inputs[-1]
    assert state.unmask(result.masked_text) == text
    assert "Nguyễn" not in repr(state)


def test_model_failure_is_not_regex_success(monkeypatch):
    monkeypatch.setenv("PII_BACKEND", "hybrid")
    monkeypatch.setenv("PII_MODEL_DIR", "fake-local")
    def broken(*args):
        raise PIIUnavailable()
    monkeypatch.setattr(pii, "model_spans", broken)
    with pytest.raises(PIIUnavailable):
        pii.mask_text("Gọi 0912345678")


def test_repeated_known_name_without_context_stays_masked():
    state = pii.MaskState()
    pii.mask_text("Họ và tên: Nguyễn Văn An", state=state)
    assert pii.mask_text("Nguyễn Văn An cần tư vấn", state=state).masked_text == "[NAME_1] cần tư vấn"


def test_state_concurrent_placeholder_assignment_is_consistent():
    state = pii.MaskState(prefix="USER_")
    with ThreadPoolExecutor(max_workers=8) as pool:
        tokens = list(pool.map(lambda _: pii.mask_text("Gọi 0912345678", state=state).masked_text, range(100)))
    assert set(tokens) == {"Gọi [USER_PHONE_1]"}
    assert state.counts == {"phone": 1}
    assert pii.MaskState(prefix="HD_").unmask(tokens[0]) == tokens[0]


def test_decode_bio_names_and_legal_dates():
    text = "An Bình 01/07/2026"
    spans = decode_bio(text, [(0, 2), (3, 7), (8, 18)], [1, 2, 3], [.9, .8, .99],
                       {1: "B-FIRSTNAME", 2: "B-LASTNAME", 3: "B-DATE"})
    assert spans == [PIISpan(0, 7, "name", .8, "model")]


def test_decode_does_not_mask_coarse_legal_location():
    assert decode_bio("Hà Nội", [(0, 6)], [1], [.99], {1: "B-CITY"}) == []
    assert decode_bio("Địa chỉ: Hà Nội", [(9, 15)], [1], [.99], {1: "B-CITY"})[0].kind == "address"


def test_original_unicode_offsets_are_not_normalized(monkeypatch):
    text = unicodedata.normalize("NFD", "Tôi là Nguyễn Văn An.")
    name = unicodedata.normalize("NFD", "Nguyễn Văn An")
    monkeypatch.setenv("PII_BACKEND", "model")
    monkeypatch.setenv("PII_MODEL_DIR", "fake-local")
    monkeypatch.setattr(pii, "model_spans", lambda t, c: [PIISpan(t.index(name), t.index(name)+len(name), "name", .9, "model")])
    result = pii.mask_text(text)
    assert result.masked_text == unicodedata.normalize("NFD", "Tôi là ") + "[NAME_1]."


def test_queue_wait_is_bounded_and_overlimit_text_is_rejected():
    detector = LocalModelDetector(PIIConfig(backend="hybrid", model_dir="unused", queue_timeout=.01, max_chars=10))
    detector._lock.acquire()
    try:
        with pytest.raises(PIIUnavailable):
            detector.detect("abc")
    finally:
        detector._lock.release()
    with pytest.raises(PIIUnavailable):
        detector.detect("x" * 11)


def test_every_token_window_including_tail_is_inferred():
    import torch
    class Tokenizer:
        model_max_length = 512
        model_input_names = ["input_ids"]
        def __call__(self, text, **kwargs):
            assert kwargs["return_overflowing_tokens"] and kwargs["stride"] == 64
            return {"input_ids": [[0, 1], [2, 3]],
                    "offset_mapping": [[(0, 1), (1, 2)], [(2, 3), (3, 4)]]}
    class Model:
        config = SimpleNamespace(id2label={0: "O", 1: "B-PERSON"}, max_position_embeddings=512)
        def __call__(self, input_ids):
            values = [[[9., 0.], [9., 0.]]] if input_ids[0, 0] == 0 else [[[9., 0.], [0., 9.]]]
            return SimpleNamespace(logits=torch.tensor(values))
    detector = LocalModelDetector(PIIConfig(backend="model", model_dir="unused"))
    detector._torch, detector._model, detector._tokenizer = torch, Model(), Tokenizer()
    assert detector.detect("abcd")[0].start == 3


def test_config_from_env_is_explicit():
    assert PIIConfig.from_env({"PII_BACKEND": "hybrid", "PII_MODEL_DIR": "local", "PII_THRESHOLD": ".7"}).threshold == .7


def test_existing_placeholder_does_not_hide_sensitive_neighbours(monkeypatch):
    monkeypatch.setenv("PII_BACKEND", "model")
    monkeypatch.setenv("PII_MODEL_DIR", "fake-local")
    monkeypatch.setattr(pii, "model_spans", lambda t, c: [PIISpan(0, len(t), "name", .99, "model")])
    result = pii.mask_text("An [USER_EMAIL_1] Bình")
    assert "An" not in result.masked_text and "Bình" not in result.masked_text
    assert "[USER_EMAIL_1]" in result.masked_text


def test_session_cannot_silently_switch_masking_policy(monkeypatch):
    state = pii.MaskState()
    pii.mask_text("Gọi 0912345678", state=state)
    monkeypatch.setenv("PII_BACKEND", "hybrid")
    monkeypatch.setenv("PII_MODEL_DIR", "new-policy")
    with pytest.raises(PIIUnavailable):
        pii.mask_text("new question", state=state)
    with pytest.raises(PIIUnavailable):
        state.unmask("[PHONE_1]")


def test_provenance_map_includes_known_value_replacements():
    from rag.quality.pii import mapped_span
    state = pii.MaskState()
    source = "Họ và tên: Nguyễn Văn An; Nguyễn Văn An xem Điều 3."
    result = pii.mask_text(source, state=state)
    start = source.index("Điều 3")
    a, b = mapped_span(result, start, start+len("Điều 3"))
    assert result.masked_text[a:b] == "Điều 3"
    assert len(result.replacements) == 2 and a != start


def test_adjacent_address_components_join_administrative_connector():
    text = "25 Nguyễn Trãi, phường Thanh Xuân"
    out = merge_spans(text, [PIISpan(0, 14, "address", .99, "model"),
                             PIISpan(text.index("Thanh"), len(text), "address", .99, "model")])
    assert out == [PIISpan(0, len(text), "address", .99, "model")]
    assert len(merge_spans("A; B", [PIISpan(0, 1, "address"), PIISpan(3, 4, "address")])) == 2
