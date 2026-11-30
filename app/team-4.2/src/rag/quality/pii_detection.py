"""Local-only PII detection. No ML imports, downloads or model loading at import time.

Rules/rendering live in pii.py. This module owns validated model spans and an
explicit, bounded single-model worker. A failed model never becomes regex-only.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import threading
import time

POLICY_VERSION = "vi-pii-bigmed-v4"
LABELS = {"PERSON": "name", "FIRSTNAME": "name", "LASTNAME": "name", "MIDDLENAME": "name",
          "EMAIL": "email", "PHONE": "phone", "BANKACCOUNT": "bank", "BANK_ACCOUNT": "bank",
          "IBAN": "bank", "NATIONAL_ID": "national_id", "SSN": "national_id",
          "TIN": "mst", "ADDRESS": "address", "STREET": "address", "BUILDINGNUMBER": "address",
          "SECONDARYADDRESS": "address", "CITY": "address", "STATE": "address", "COUNTY": "address",
          "LOCATION": "address",
          "ZIPCODE": "address", "BIRTHDATE": "dob", "DATEOFBIRTH": "dob",
          "PASSPORT": "passport", "INSURANCE_ID": "insurance",
          "ACCOUNTNAME": "account_name", "AGE": "age", "AMOUNT": "amount",
          "BIC": "bic", "BITCOINADDRESS": "bitcoin_address",
          "CREDITCARD": "credit_card", "CREDITCARDISSUER": "credit_card_issuer",
          "CURRENCY": "currency", "CURRENCYCODE": "currency_code",
          "CURRENCYNAME": "currency_name", "CURRENCYSYMBOL": "currency_symbol",
          "CVV": "cvv", "DATE": "date", "ETHEREUMADDRESS": "ethereum_address",
          "EYECOLOR": "eye_color", "GENDER": "gender", "GPSCOORDINATES": "gps_coordinates",
          "HEIGHT": "height", "IMEI": "imei", "IPADDRESS": "ip_address",
          "JOBDEPARTMENT": "job_department", "JOBTITLE": "job_title",
          "LITECOINADDRESS": "litecoin_address", "MACADDRESS": "mac_address",
          "MASKEDNUMBER": "masked_number", "OCCUPATION": "occupation",
          "ORDINALDIRECTION": "ordinal_direction", "ORGANIZATION": "organization",
          "PASSWORD": "password", "PIN": "pin", "PREFIX": "prefix",
          "SEX": "sex", "TIME": "time", "URL": "url", "USERAGENT": "user_agent",
          "USERNAME": "username", "VIN": "vin", "VRM": "vrm",
          "MISCELLANEOUS": "miscellaneous"}
KINDS = frozenset(LABELS.values()) | {"cccd", "cmnd"}
# These labels describe legal facts as well as individuals. The legal policy
# deliberately leaves them unchanged; all enables every recognized model label.
# This is an explicit policy, not a claim of perfect contextual classification.
LEGAL_PRESERVED_LABELS = frozenset({
    "AGE", "AMOUNT", "CREDITCARDISSUER", "CURRENCY", "CURRENCYCODE", "CURRENCYNAME",
    "CURRENCYSYMBOL", "DATE", "EYECOLOR", "GENDER", "HEIGHT", "JOBDEPARTMENT",
    "JOBTITLE", "OCCUPATION", "ORDINALDIRECTION", "ORGANIZATION", "PREFIX", "SEX", "TIME",
    "MISCELLANEOUS",
})
GLINER_LABELS = ("PERSON", "EMAIL", "PHONE", "BANK_ACCOUNT", "NATIONAL_ID", "TIN",
                 "ADDRESS", "BIRTHDATE", "PASSPORT", "INSURANCE_ID")
_ADDRESS_CONTEXT = re.compile(r"địa chỉ|cư trú|thường trú|tạm trú|sống tại|nhà ở|address|reside", re.I)
_ADDRESS_GAP = re.compile(r"[\s,]*(?:(?:phường|quận|xã|huyện|tỉnh|thành phố|tp\.?)\s+)?", re.I)


class PIIUnavailable(RuntimeError):
    """Safe public error; never attach the SDK exception or raw input."""

    def __init__(self, reason='unavailable') -> None:
        messages = {
            'unavailable': "Bộ che thông tin cá nhân chưa sẵn sàng; yêu cầu đã dừng để bảo vệ dữ liệu.",
            'queue_busy': "Bộ che thông tin cá nhân đang bận; hãy thử lại sau.",
            'worker_unready': "Bộ che thông tin cá nhân đã dừng; cần người vận hành kiểm tra hoặc khởi động lại.",
        }
        self.reason = reason if reason in messages else 'unavailable'
        super().__init__(messages[self.reason])


@dataclass(frozen=True)
class PIISpan:
    start: int
    end: int
    kind: str
    score: float = 1.0
    source: str = "rules"


@dataclass(frozen=True)
class PIIConfig:
    backend: str = "regex"          # explicit legacy baseline; hybrid/model opt-in after evaluation
    model_kind: str = "token-classification"
    model_dir: str = ""
    device: str = "cpu"
    dtype: str = "float32"
    threshold: float = 0.5
    max_tokens: int = 256
    overlap: int = 64
    queue_timeout: float = 1.0
    max_chars: int = 200_000
    cpu_threads: int = 4
    inference_timeout: float = 30.0
    entity_policy: str = "legal"    # legal preserves general legal facts; all masks all labels
    enhancement: str = "none"
    thresholds_file: str = ""
    thresholds_sha256: str = ""

    def __post_init__(self):
        if self.enhancement not in {'none', 'structured-v1'}:
            raise ValueError('PII_ENHANCEMENT must be none|structured-v1')
        if self.enhancement == 'structured-v1':
            if (self.backend != 'hybrid' or self.model_kind != 'token-classification'
                    or not self.thresholds_file or not re.fullmatch('[a-f0-9]{64}', self.thresholds_sha256)
                    or self.max_chars > 200_000 or self.max_tokens > 256 or self.overlap > 64
                    or self.queue_timeout > 1 or self.inference_timeout > 30):
                raise ValueError('Invalid structured PII profile/artifact configuration')
        elif self.thresholds_file or self.thresholds_sha256:
            raise ValueError('Threshold artifact requires structured-v1')
        if self.backend not in {"regex", "model", "hybrid"}:
            raise ValueError("PII_BACKEND must be regex|model|hybrid")
        if self.model_kind not in {"token-classification", "gliner2"}:
            raise ValueError("PII_MODEL_KIND must be token-classification|gliner2")
        if self.entity_policy not in {"legal", "all"}:
            raise ValueError("PII_ENTITY_POLICY must be legal|all")
        if self.device not in {"cpu", "cuda"} or self.dtype not in {"float32", "float16"}:
            raise ValueError("Invalid PII_DEVICE/PII_DTYPE")
        if self.device == "cpu" and self.dtype == "float16":
            raise ValueError("CPU PII inference requires float32")
        if not math.isfinite(self.threshold) or not 0 < self.threshold <= 1:
            raise ValueError("PII_THRESHOLD must be finite and in (0,1]")
        if not 32 <= self.max_tokens <= 512 or not 0 <= self.overlap < self.max_tokens - 2:
            raise ValueError("Invalid PII_MAX_TOKENS/PII_OVERLAP")
        if not math.isfinite(self.queue_timeout) or self.queue_timeout <= 0 or self.max_chars < 1:
            raise ValueError("Invalid PII queue/input limits")
        if not 1 <= self.cpu_threads <= 64:
            raise ValueError("PII_CPU_THREADS must be in [1,64]")
        if not math.isfinite(self.inference_timeout) or self.inference_timeout <= 0:
            raise ValueError("Invalid PII_INFERENCE_TIMEOUT")
        if self.backend != "regex" and not self.model_dir:
            raise ValueError("PII_MODEL_DIR is required for model/hybrid")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        env = os.environ if env is None else env
        converters = {"threshold": float, "max_tokens": int, "overlap": int,
                      "queue_timeout": float, "max_chars": int, "cpu_threads": int, "inference_timeout": float}
        return cls(**{key: converters.get(key, str)(env["PII_" + key.upper()])
                      for key in cls.__dataclass_fields__ if env.get("PII_" + key.upper())})


def sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_manifest(folder: Path) -> dict:
    """Verify every loadable artifact, not just the weights, before ML import."""
    try:
        folder = folder.resolve(strict=True)
        manifest = json.loads((folder / "pii-manifest.json").read_text(encoding="utf-8"))
        files = manifest["files"]
        if (manifest.get("format") != 1 or not re.fullmatch(r"[a-f0-9]{40}", manifest["revision"])
                or not files or not {"config.json", "tokenizer.json", "model.safetensors"} <= files.keys()):
            raise ValueError()
        actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and ".cache" not in p.relative_to(folder).parts
                  and p.name != "pii-manifest.json"}
        if actual != files.keys():
            raise ValueError()
        for name, digest in files.items():
            path = (folder / name).resolve(strict=True)
            if not path.is_relative_to(folder) or path.suffix in {".py", ".bin", ".pkl", ".pt"}:
                raise ValueError()
            if sha256_file(path) != digest:
                raise ValueError()
        return manifest
    except Exception:
        raise PIIUnavailable() from None


def fingerprint(config: PIIConfig | None = None) -> str:
    config = config or PIIConfig.from_env()
    if config.enhancement != 'none':
        from rag.quality.pii_runtime import effective_policy
        return effective_policy(config)[0]
    if config.backend == "regex":
        return "regex-v1"
    return _model_fingerprint(config)


@lru_cache(maxsize=2)
def _model_fingerprint(config: PIIConfig) -> str:
    manifest = verify_manifest(Path(config.model_dir))
    values = asdict(config)
    values.pop("model_dir")  # deployment path is not model identity
    for name in ('enhancement', 'thresholds_file', 'thresholds_sha256'):
        values.pop(name)
    packages = ["torch", "transformers", "tokenizers", "safetensors"]
    if config.model_kind == "gliner2":
        packages.append("gliner2")
    try:
        versions = {p: importlib.metadata.version(p) for p in packages}
    except importlib.metadata.PackageNotFoundError:
        raise PIIUnavailable() from None
    raw = json.dumps([POLICY_VERSION, values, manifest, versions], sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def validate_spans(text: str, spans: Sequence[PIISpan]) -> list[PIISpan]:
    for span in spans:
        if (type(span.start) is not int or type(span.end) is not int
                or not 0 <= span.start < span.end <= len(text) or span.kind not in KINDS
                or not math.isfinite(span.score) or not 0 <= span.score <= 1):
            raise PIIUnavailable()
    return list(spans)


def merge_spans(text: str, spans: Sequence[PIISpan]) -> list[PIISpan]:
    """Union overlapping spans; never discard a later span's sensitive suffix."""
    ordered = sorted(validate_spans(text, spans), key=lambda s: (s.start, s.end, s.kind))
    out: list[PIISpan] = []
    for s in ordered:
        address_gap = (out and s.kind == out[-1].kind == "address" and s.start >= out[-1].end
                       and s.start-out[-1].end <= 40
                       and _ADDRESS_GAP.fullmatch(text[out[-1].end:s.start]))
        if out and (s.start < out[-1].end or (
                s.kind == out[-1].kind and s.kind in {"name", "address"}
                and s.start > out[-1].end and text[out[-1].end:s.start].isspace()) or address_gap):
            old = out.pop()
            preferred = old if old.source == "rules" or s.source != "rules" else s
            out.append(PIISpan(old.start, max(old.end, s.end), preferred.kind,
                               max(old.score, s.score), preferred.source))
        else:
            out.append(s)
    return out


def decode_bio(text: str, offsets, label_ids, scores, id2label, *, entity_policy="legal") -> list[PIISpan]:
    """Decode on original character offsets; adjacent name components form one span."""
    spans = []
    current = None
    current_entity = None
    for (start, end), label_id, score in zip(offsets, label_ids, scores, strict=True):
        label = id2label[int(label_id)]
        prefix, _, entity = label.partition("-")
        kind = LABELS.get(entity)
        if entity_policy == "legal" and entity in LEGAL_PRESERVED_LABELS:
            kind = None
        # Coarse locations are PII only with private address context.
        if entity_policy == "legal" and entity in {"CITY", "COUNTY", "STATE", "ZIPCODE", "LOCATION"} and not _ADDRESS_CONTEXT.search(text[max(0, start-160):start]):
            kind = None
        if start == end or not kind:
            if current:
                spans.append(current)
                current = None
                current_entity = None
            continue
        part = PIISpan(int(start), int(end), kind, float(score), "model")
        # Some BigMed classes have B labels only. Join adjoining subword pieces
        # of the same label so a card/password is not split into partial secrets.
        if (current and current.kind == kind and (prefix == "I" or kind in {"name", "address"}
                or (entity == current_entity and start == current.end))
                and start >= current.end and not text[current.end:start].strip()):
            current = PIISpan(current.start, part.end, kind, min(current.score, part.score), "model")
        else:
            if current:
                spans.append(current)
            current = part
        current_entity = entity
    if current:
        spans.append(current)
    return validate_spans(text, spans)


class LocalModelDetector:
    def __init__(self, config: PIIConfig):
        self.config = config
        self._lock = threading.Lock()
        self._model = self._tokenizer = None
        self._torch = None

    def _load(self):
        cfg = self.config
        fingerprint(cfg)  # verifies local artifacts before any library loading
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        if cfg.device == "cuda" and not torch.cuda.is_available():
            raise PIIUnavailable()
        if cfg.device == "cpu":
            torch.set_num_threads(cfg.cpu_threads)
        path = str(Path(cfg.model_dir).resolve())
        self._torch = torch
        if cfg.model_kind == "gliner2":
            from gliner2 import GLiNER2
            # Verified complete local directory; no Hub repo resolution.
            model = GLiNER2.from_pretrained(path, local_files_only=True, attention_backend="standard")
            tokenizer = model.processor.tokenizer
        else:
            metadata_path = Path(path) / "tokenizer_config.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
            # Transformers 5 metadata can serialize an unnamed list where 4.x
            # expects a named mapping. Token IDs remain in tokenizer.json.
            compatibility = {"extra_special_tokens": {}} if isinstance(metadata.get("extra_special_tokens"), list) else {}
            tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False, **compatibility)
            model = AutoModelForTokenClassification.from_pretrained(
                path, local_files_only=True, trust_remote_code=False, use_safetensors=True)
            labels = {label.removeprefix("B-").removeprefix("I-")
                      for label in model.config.id2label.values()} - {"O"}
            if not labels or labels - LABELS.keys():
                raise PIIUnavailable()
        if not tokenizer.is_fast:
            raise PIIUnavailable()
        dtype = torch.float16 if cfg.dtype == "float16" else torch.float32
        model.to(device=cfg.device, dtype=dtype).eval()
        self._model, self._tokenizer = model, tokenizer

    def detect(self, text: str) -> list[PIISpan]:
        cfg = self.config
        if len(text) > cfg.max_chars or not self._lock.acquire(timeout=cfg.queue_timeout):
            raise PIIUnavailable()
        try:
            if self._model is None:
                self._load()
            with self._torch.inference_mode():
                spans = self._infer(text)
            return merge_spans(text, [s for s in spans if s.score >= cfg.threshold])
        except Exception:
            # Do not retain SDK exceptions with raw text in a traceback chain.
            raise PIIUnavailable() from None
        finally:
            self._lock.release()

    def detect_entities(self, text: str, *, deadline=None):
        """Unthresholded raw-label candidates using this worker's verified model."""
        cfg = self.config
        if (cfg.model_kind != "token-classification" or len(text) > cfg.max_chars
                or not self._lock.acquire(timeout=cfg.queue_timeout)):
            raise PIIUnavailable()
        try:
            if self._model is None:
                self._load()
            with self._torch.inference_mode():
                return self._infer_entities(text) if deadline is None else self._infer_entities(text, deadline=deadline)
        except Exception:
            raise PIIUnavailable() from None
        finally:
            self._lock.release()

    def _infer_entities(self, text: str, *, max_windows: int = 1024, deadline=None):
        from rag.quality.pii_candidates import decode_entities, merge_candidates

        cfg, tokenizer, model, torch = self.config, self._tokenizer, self._model, self._torch
        deadline = min(time.monotonic() + cfg.inference_timeout, deadline) if deadline is not None else time.monotonic() + cfg.inference_timeout
        limit = min(cfg.max_tokens, tokenizer.model_max_length,
                    getattr(model.config, "max_position_embeddings", 512))
        if cfg.model_kind != "token-classification" or cfg.overlap >= limit - 2:
            raise PIIUnavailable()
        encoded = tokenizer(text, return_offsets_mapping=True, return_overflowing_tokens=True,
                            truncation=True, max_length=limit, stride=cfg.overlap, padding=False)
        windows = encoded["offset_mapping"]
        if (type(max_windows) is not int or not 1 <= max_windows <= 1024
                or not 1 <= len(windows) <= max_windows
                or any(len(v) != len(windows) for k, v in encoded.items()
                       if k in tokenizer.model_input_names)):
            raise PIIUnavailable()
        out = []
        for i, offsets in enumerate(windows):
            if time.monotonic() > deadline:
                raise PIIUnavailable()
            inputs = {k: torch.tensor([v[i]], device=cfg.device)
                      for k, v in encoded.items() if k in tokenizer.model_input_names}
            probabilities = model(**inputs).logits[0].float().softmax(-1)
            scores, ids = probabilities.max(-1)
            out.extend(decode_entities(text, offsets, ids.tolist(), scores.tolist(), model.config.id2label))
            if len(out) > 20_000:
                raise PIIUnavailable()
            if time.monotonic() > deadline:
                raise PIIUnavailable()
        return merge_candidates(text, out)

    def _infer(self, text: str) -> list[PIISpan]:
        cfg, tokenizer, model, torch = self.config, self._tokenizer, self._model, self._torch
        limit = min(cfg.max_tokens, tokenizer.model_max_length,
                    getattr(model.config, "max_position_embeddings", 512))
        if cfg.model_kind == "gliner2":
            limit = min(limit, 256)  # leave encoder room for schema tokens
        if cfg.overlap >= limit - 2:
            raise PIIUnavailable()
        encoded = tokenizer(text, return_offsets_mapping=True, return_overflowing_tokens=True,
                            truncation=True, max_length=limit, stride=cfg.overlap, padding=False)
        out = []
        deadline = time.monotonic() + cfg.inference_timeout
        for i, offsets in enumerate(encoded["offset_mapping"]):
            if time.monotonic() > deadline:
                raise PIIUnavailable()
            if cfg.model_kind == "gliner2":
                # Reserve encoder capacity for the schema that GLiNER prepends.
                real = [(a, b) for a, b in offsets if b > a]
                if not real:
                    continue
                start, end = real[0][0], real[-1][1]
                result = model.extract_entities(text[start:end], list(GLINER_LABELS),
                                                threshold=cfg.threshold, include_spans=True,
                                                include_confidence=True)
                for label, entities in result["entities"].items():
                    for entity in entities:
                        a, b = int(entity["start"]), int(entity["end"])
                        if not 0 <= a < b <= end-start:
                            raise PIIUnavailable()
                        out.append(PIISpan(start+a, start+b, LABELS[label], float(entity["confidence"]), "model"))
            else:
                inputs = {k: torch.tensor([v[i]], device=cfg.device)
                          for k, v in encoded.items() if k in tokenizer.model_input_names}
                probabilities = model(**inputs).logits[0].float().softmax(-1)
                scores, ids = probabilities.max(-1)
                out.extend(decode_bio(text, offsets, ids.tolist(), scores.tolist(), model.config.id2label,
                                      entity_policy=cfg.entity_policy))
        if time.monotonic() > deadline:
            raise PIIUnavailable()
        return out


@lru_cache(maxsize=1)
def _cached_model_detector(config: PIIConfig) -> LocalModelDetector:
    return LocalModelDetector(config)


_factory_lock = threading.Lock()


def get_model_detector(config: PIIConfig) -> LocalModelDetector:
    if config.enhancement != 'none':
        config = replace(config, enhancement='none', thresholds_file='', thresholds_sha256='')
    with _factory_lock:
        return _cached_model_detector(config)


def model_spans(text: str, config: PIIConfig) -> list[PIISpan]:
    return get_model_detector(config).detect(text)


def transport_text(text: str) -> str:
    """Defense at external service boundaries; legacy baseline stays explicit."""
    if PIIConfig.from_env().backend == "regex":
        return text
    from rag.quality.pii import MaskState, mask_text
    return mask_text(text, state=MaskState(prefix="SAFE_")).masked_text


def transport_payload(payload):
    """Validate/mask an entire external payload before any cache/egress."""
    config = PIIConfig.from_env()
    if config.enhancement == 'none':
        if isinstance(payload, list):
            return [transport_text(text) for text in payload]
        return payload
    from rag.quality.pii_runtime import mask_payload
    from rag.quality.pii import MaskState
    return mask_payload(payload, MaskState(prefix='SAFE_'))


def cache_namespace() -> str:
    cfg = PIIConfig.from_env()
    return "" if cfg.backend == "regex" else fingerprint(cfg)
