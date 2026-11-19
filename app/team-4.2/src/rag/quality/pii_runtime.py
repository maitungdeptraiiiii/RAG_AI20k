"""Opt-in masking lifecycle and payload transactions. No ML import at startup.

Native CUDA cannot be preempted. The watchdog latches readiness and blocks late
publication; a hung kernel requires process restart. There is no hard wall-time
or automatic recovery claim. One shared admission gate protects model loading
and inference, including calls from distinct sessions.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import threading
import time
import unicodedata

from rag.quality.pii_detection import PIIConfig, PIIUnavailable, _model_fingerprint, get_model_detector
from rag.quality.pii_thresholds import load_thresholds
from rag.quality.pii_views import TrustIssuer, _validate_text

LIMITS_VERSION = 'pii-limits-v1'
MAX_REGISTRY = 20_000
LIMITS = {'chars': 200_000, 'bytes': 800_000, 'fields': 2048, 'depth': 32,
          'windows': 1024, 'candidates': 20_000, 'registry': MAX_REGISTRY,
          'field_chars': 1024, 'regions': 128, 'compact_views': 4,
          'active': 1, 'queue': 2, 'wait_seconds': 1., 'deadline_seconds': 30.}
_deadline = ContextVar('pii_payload_deadline', default=None)


def check_deadline(deadline=None):
    deadline = _deadline.get() if deadline is None else deadline
    if deadline is not None and time.monotonic() >= deadline:
        _worker.latch()
        raise PIIUnavailable('worker_unready')


@contextmanager
def payload_scope(config):
    existing = _deadline.get()
    token = None
    if existing is None:
        token = _deadline.set(time.monotonic() + min(30., config.inference_timeout))
    try:
        check_deadline()
        yield
        check_deadline()
    except PIIUnavailable:
        # Resolver/rules may themselves reject an expired deadline. Latch just
        # as for a successful-but-late return, rather than leaving admission ready.
        check_deadline()
        raise
    finally:
        if token is not None:
            _deadline.reset(token)


@lru_cache(maxsize=2)
def _policy(config):
    artifact = load_thresholds(config.thresholds_file, config.model_dir,
                               expected_sha256=config.thresholds_sha256,
                               entity_policy=config.entity_policy)
    base = replace(config, enhancement='none', thresholds_file='', thresholds_sha256='')
    folder = Path(__file__).parent
    sources = {name: hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in
               ('pii.py', 'pii_detection.py', 'pii_runtime.py', 'pii_candidates.py',
                'pii_views.py', 'pii_recognizers.py', 'pii_resolver.py', 'pii_thresholds.py')}
    for name in ('contracts/llm_json.py', 'ingest/tables.py', 'quality/apply.py',
                 'generate/llm.py', 'index/embedder.py', 'retrieve/rerank.py',
                 'agent/orchestrator.py', 'pipeline.py'):
        sources[name] = hashlib.sha256((folder.parent/name).read_bytes()).hexdigest()
    identity = [_model_fingerprint(base), config.enhancement, artifact.digest,
                LIMITS_VERSION, LIMITS, unicodedata.unidata_version,
                importlib.metadata.version('regex'), sources]
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return digest, artifact


def effective_policy(config):
    # Recheck the small artifact on every boundary: in-place edits do not silently
    # reuse an old cached policy. Model files are sealed at process startup.
    try:
        with Path(config.thresholds_file).open('rb') as stream:
            raw = stream.read(65_537)
        if len(raw) > 65_536 or hashlib.sha256(raw).hexdigest() != config.thresholds_sha256:
            raise PIIUnavailable()
        return _policy(config)
    except Exception:
        raise PIIUnavailable() from None


class ModelWorker:
    def __init__(self):
        self._admission = threading.BoundedSemaphore(3)  # active + two pending
        self._active = threading.Lock()
        self._state = threading.Lock()
        self._ready = True
        self._running = False
        self._queued = 0
        self._loaded = False
        self._model_key = None

    def latch(self):
        with self._state:
            self._ready = False

    def status(self):
        with self._state:
            return {'ready': self._ready, 'active': self._running,
                    'queued': self._queued, 'loaded': self._loaded}

    def run(self, operation, deadline, queue_timeout=1., model_key=None):
        if not self.status()['ready']:
            raise PIIUnavailable('worker_unready')
        if not self._admission.acquire(blocking=False):
            raise PIIUnavailable('queue_busy')
        acquired = False
        timer = None
        with self._state:
            self._queued += 1
        try:
            acquired = self._active.acquire(timeout=max(0., min(queue_timeout, deadline-time.monotonic())))
            with self._state:
                self._queued -= 1
            if not acquired:
                if not self.status()['ready']:
                    raise PIIUnavailable('worker_unready')
                if time.monotonic() >= deadline:
                    self.latch(); raise PIIUnavailable('worker_unready')
                raise PIIUnavailable('queue_busy')
            if not self.status()['ready'] or time.monotonic() >= deadline:
                self.latch(); raise PIIUnavailable('worker_unready')
            with self._state:
                if self._model_key is not None and model_key is not None and self._model_key != model_key:
                    self._ready = False
                    raise PIIUnavailable('worker_unready')
                self._model_key = model_key
                self._running = True
            timer = threading.Timer(max(0., deadline-time.monotonic()), self.latch)
            timer.daemon = True
            timer.start()
            try:
                result = operation()
            except Exception:
                self.latch()
                raise PIIUnavailable('worker_unready') from None
            if time.monotonic() >= deadline or not self.status()['ready']:
                self.latch(); raise PIIUnavailable('worker_unready')
            with self._state:
                self._loaded = True
            return result
        finally:
            if timer is not None:
                timer.cancel()
            if acquired:
                with self._state:
                    self._running = False
                self._active.release()
            self._admission.release()


_worker = ModelWorker()


def raw_candidates(text, config):
    deadline = _deadline.get() or time.monotonic()+min(30., config.inference_timeout)
    # A changed model/device requires a process restart, not a second GPU model.
    key = replace(config, model_dir=str(Path(config.model_dir).resolve()),
                  enhancement='none', thresholds_file='', thresholds_sha256='')
    return _worker.run(lambda: get_model_detector(config).detect_entities(text, deadline=deadline),
                       deadline, config.queue_timeout, key)


class TrustedText(str):
    """Internal exact-text capability. Plain JSON/concat loses it by design."""
    def __new__(cls, text, issuer, claim, policy):
        value = super().__new__(cls, text)
        value._issuer, value._claim, value._policy = issuer, claim, policy
        return value


def trust_parts(text, policy):
    if isinstance(text, TrustedText):
        if text._policy != policy:
            raise PIIUnavailable()
        intervals = text._issuer.verify(str(text), text._claim, policy)
        return text._issuer, text._claim, intervals
    return None, None, ()


def issue_text(text, intervals, state, policy):
    if state._issuer is None:
        state._issuer = TrustIssuer(object(), object())
    return TrustedText(text, state._issuer,
                       state._issuer.issue(text, tuple(intervals), policy), policy)


def serialize_payload(payload, state):
    """JSON encoding with explicit per-character interval maps, never spelling trust."""
    config = PIIConfig.from_env()
    state._pin(config)
    preflight(payload, config)
    chunks, intervals = [], []
    position = 0
    def append(text):
        nonlocal position
        chunks.append(text); position += len(text)
    def encode(value):
        if isinstance(value, str):
            _, _, source_intervals = trust_parts(value, state._policy)
            append('"')
            mapping = []
            for char in value:
                start = position
                append(json.dumps(char, ensure_ascii=False)[1:-1])
                mapping.append((start, position))
            for a, b in source_intervals:
                intervals.append((mapping[a][0], mapping[b-1][1]))
            append('"')
        elif isinstance(value, (list, tuple)):
            append('[')
            for index, part in enumerate(value):
                if index: append(', ')
                encode(part)
            append(']')
        elif isinstance(value, dict):
            append('{')
            for index, (key, part) in enumerate(value.items()):
                if index: append(', ')
                if not isinstance(key, str):
                    raise PIIUnavailable()
                encode(key); append(': '); encode(part)
            append('}')
        else:
            append(json.dumps(value, allow_nan=False))
    try:
        encode(payload)
        text = ''.join(chunks)
        _validate_text(text)
        return issue_text(text, sorted(intervals), state, state._policy)
    except Exception:
        raise PIIUnavailable() from None


def preflight(payload, config):
    chars = byte_count = fields = 0
    ancestors = set()
    def visit(value, depth):
        nonlocal chars, byte_count, fields
        fields += 1
        if fields > LIMITS['fields'] or depth > LIMITS['depth']:
            raise PIIUnavailable()
        if isinstance(value, str):
            text = str(value)
            _validate_text(text)
            chars += len(text)
            byte_count += len(text.encode('utf-8'))
            if chars > min(config.max_chars, LIMITS['chars']) or byte_count > LIMITS['bytes']:
                raise PIIUnavailable()
        elif isinstance(value, (list, tuple, dict)):
            marker = id(value)
            if marker in ancestors:
                raise PIIUnavailable()
            ancestors.add(marker)
            if isinstance(value, dict):
                for key, part in value.items():
                    if not isinstance(key, str):
                        raise PIIUnavailable()
                    visit(key, depth+1); visit(part, depth+1)
            else:
                for part in value:
                    visit(part, depth+1)
            ancestors.remove(marker)
        elif value is not None:
            if type(value) not in (int, float, bool) or (type(value) is float and not math.isfinite(value)):
                raise PIIUnavailable()
            try:
                text = str(value)
            except Exception:
                raise PIIUnavailable() from None
            chars += len(text)
            byte_count += len(text.encode('utf-8'))
            if chars > min(config.max_chars, LIMITS['chars']) or byte_count > LIMITS['bytes']:
                raise PIIUnavailable()
    visit(payload, 0)


def mask_payload(payload, state):
    from rag.quality.pii import mask_text
    from rag.quality.pii_candidates import RAW_KINDS
    from rag.quality.pii_detection import LEGAL_PRESERVED_LABELS
    from rag.quality.pii_recognizers import _ALIASES, _fold
    config = PIIConfig.from_env()
    preflight(payload, config)
    with state._lock, state.transaction(), payload_scope(config):
        state._pin(config)
        def walk(value, hint=None):
            if isinstance(value, str):
                return mask_text(value, state=state, _field_label=hint).masked_text
            if isinstance(value, (list, tuple)):
                parts = [walk(part, hint) for part in value]
                return tuple(parts) if isinstance(value, tuple) else parts
            if isinstance(value, dict):
                result = {}
                for key, part in value.items():
                    safe_key = walk(key)
                    if safe_key in result:
                        raise PIIUnavailable()
                    label = _ALIASES.get(_fold(str(key)))
                    if config.entity_policy == 'legal' and label in LEGAL_PRESERVED_LABELS:
                        label = None
                    result[safe_key] = walk(part, label if label in RAW_KINDS else None)
                return result
            # Numeric scalar under a private schema key must not be sent raw.
            if hint is not None and value is not None:
                return mask_text(str(value), state=state, _field_label=hint).masked_text
            return value
        result = walk(payload)
        check_deadline()
        return result


def mask_query_history(query, history, state):
    """One protected query/history transaction, with query-only finding counts."""
    from rag.quality.pii import mask_text
    config = PIIConfig.from_env()
    preflight({'query': query, 'history': list(history or [])}, config)
    with state._lock, state.transaction(), payload_scope(config):
        history = mask_payload(list(history or []), state)
        before = state.counts
        query = mask_text(query, state=state).masked_text
        counts = {kind: count-before.get(kind, 0) for kind, count in state.counts.items()
                  if count-before.get(kind, 0)}
        return query, history, counts


def operator_record(config=None):
    config = config or PIIConfig.from_env()
    if config.enhancement == 'none':
        return {'enhancement': 'none', 'configured': True, 'activated': False}
    policy, artifact = effective_policy(config)
    worker = _worker.status()
    worker['ready'] = worker['ready'] and worker['loaded']
    return {'enhancement': config.enhancement, 'configured': True, 'activated': True,
            'policy': policy, 'entity_policy': config.entity_policy,
            'threshold_digest': artifact.digest, 'limits_version': LIMITS_VERSION,
            'worker': worker}
