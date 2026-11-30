"""Enhanced runtime contracts; synthetic values and no remote inference."""
import hashlib
import json
import threading
import time
import sys
from types import SimpleNamespace
from dataclasses import asdict, replace
from concurrent.futures import ThreadPoolExecutor

import pytest

from rag.quality import pii, pii_detection as detection
from rag.quality.pii_detection import PIIConfig, PIIUnavailable


@pytest.fixture
def enhanced(monkeypatch):
    from rag.quality import pii_runtime as runtime
    cfg = PIIConfig(backend='hybrid', model_dir='sealed', enhancement='structured-v1',
                    thresholds_file='thresholds.json', thresholds_sha256='a'*64)
    monkeypatch.setattr(PIIConfig, 'from_env', classmethod(lambda cls, env=None: cfg))
    artifact = type('Artifact', (), {'thresholds': {}, 'digest': 'a'*64})()
    monkeypatch.setattr(runtime, 'effective_policy', lambda config: ('policy-a', artifact))
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, config: [])
    return cfg, runtime


def test_feature_off_fingerprint_is_original_algorithm(monkeypatch):
    manifest = {'files': {}, 'revision': 'a'*40}
    monkeypatch.setattr(detection, 'verify_manifest', lambda _: manifest)
    monkeypatch.setattr(detection.importlib.metadata, 'version', lambda _: 'test')
    detection._model_fingerprint.cache_clear()
    cfg = PIIConfig(backend='hybrid', model_dir='sealed')
    values = asdict(cfg)
    for name in ('model_dir', 'enhancement', 'thresholds_file', 'thresholds_sha256'):
        values.pop(name)
    expected = hashlib.sha256(json.dumps([detection.POLICY_VERSION, values, manifest,
        {key:'test' for key in ('torch','transformers','tokenizers','safetensors')}], sort_keys=True).encode()).hexdigest()
    assert detection.fingerprint(cfg) == expected


@pytest.mark.parametrize('kwargs', [
    {'enhancement':'other'}, {'enhancement':'structured-v1'},
    {'backend':'hybrid','model_dir':'sealed','enhancement':'structured-v1','thresholds_file':'x'},
    {'thresholds_file':'x'},
])
def test_enhancement_configuration_rejects_incomplete_or_unknown(kwargs):
    with pytest.raises(ValueError):
        PIIConfig(**kwargs)


def test_secret_case_and_spaces_have_exact_identity_and_restore(enhanced):
    state = pii.MaskState(prefix='USER_')
    results = [pii.mask_text('PASSWORD: "'+value+'"', state=state)
               for value in (' Ab c ', ' ab c ', 'Abc')]
    assert state.counts['password'] == 3
    for result, value in zip(results, (' Ab c ', ' ab c ', 'Abc')):
        assert state.unmask(result.masked_text) == 'PASSWORD: "'+value+'"'


def test_fake_placeholder_is_scanned_and_rendered_capability_reused(enhanced):
    result = pii.mask_text('[USER_PHONE_0912345678]')
    assert '0912345678' not in result.masked_text
    assert pii.mask_text(result.masked_text).masked_text == result.masked_text
    # Copying to a plain string drops trust; that copy must be scanned again.
    assert type(str(result.masked_text)) is str


def test_field_placeholder_trust_survives_explicit_json_encoding(enhanced):
    _, runtime = enhanced
    state = pii.MaskState(prefix='HD_')
    payload = runtime.mask_payload({'password': ' AbC ', 'phone': '0912345678'}, state)
    rendered = runtime.serialize_payload(payload, state)
    assert json.loads(rendered)['password'] == '[HD_PASSWORD_1]'
    scanned = pii.mask_text(rendered, state=state)
    assert scanned.masked_text == rendered
    assert state.counts == {'password': 1, 'phone': 1}


def test_untrusted_whitespace_field_never_masks_neighbor(enhanced):
    result = pii.mask_text('PHONE: "   "; DATE: "01/02/2028"')
    assert '01/02/2028' in result.masked_text
    assert all(end <= 13 for start, end, kind in result.spans)


def test_table_schema_masks_entire_value_despite_partial_prediction(enhanced, monkeypatch):
    from rag.quality.pii_candidates import Candidate
    _, runtime = enhanced
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, config:
                        [Candidate(0, 2, 'PASSWORD', 'password', 'model', .99)])
    state = pii.MaskState()
    result, findings = pii.mask_cells(((' AbC ',),), column_types={0:'password'}, state=state)
    assert result == (('[PASSWORD_1]',),)
    assert state.unmask(result[0][0]) == ' AbC '


def test_table_metadata_participates_in_preflight_and_atomic_state(enhanced, monkeypatch):
    from rag.ingest.tables import ParsedTable, mask_table
    _, runtime = enhanced
    monkeypatch.setattr(runtime, 'raw_candidates', lambda *args: pytest.fail('must preflight first'))
    table = ParsedTable(headers=(('email',),), rows=(('a@example.test',),), notes=(),
                        source_name='synthetic.txt', unit='\ud800')
    state = pii.MaskState()
    with pytest.raises(PIIUnavailable): mask_table(table, state)
    assert not state._raw


def test_artifact_edit_is_rejected_even_when_policy_cached(tmp_path, monkeypatch):
    from rag.quality import pii_runtime as runtime
    path = tmp_path/'thresholds.json'; path.write_bytes(b'{}')
    cfg = PIIConfig(backend='hybrid', model_dir='sealed', enhancement='structured-v1',
                    thresholds_file=str(path), thresholds_sha256=hashlib.sha256(b'{}').hexdigest())
    monkeypatch.setattr(runtime, '_policy', lambda config: ('policy', None))
    assert runtime.effective_policy(cfg) == ('policy', None)
    path.write_bytes(b'{ }')
    with pytest.raises(PIIUnavailable): runtime.effective_policy(cfg)


def test_changed_policy_halts_existing_state(enhanced, monkeypatch):
    _, runtime = enhanced
    state = pii.MaskState()
    pii.mask_text('email a@example.test', state=state)
    monkeypatch.setattr(runtime, 'effective_policy', lambda config: ('policy-b', None))
    with pytest.raises(PIIUnavailable):
        pii.mask_text('another text', state=state)
    with pytest.raises(PIIUnavailable):
        state.unmask('[EMAIL_1]')


def test_payload_private_scalar_and_atomic_last_field_failure(enhanced):
    from rag.contracts.llm_json import mask_payload
    state = pii.MaskState()
    result = mask_payload({'password':'  AbC  ', 'nested': {'phone':'broken OCR'}}, state)
    assert 'AbC' not in json.dumps(result)
    assert 'broken OCR' not in json.dumps(result)
    before = (dict(state._raw), dict(state.known), state.counts)
    with pytest.raises(PIIUnavailable):
        mask_payload(['a@example.test', '\ud800'], state)
    assert (dict(state._raw), dict(state.known), state.counts) == before


def test_payload_limits_and_cycles_fail_before_inference(enhanced, monkeypatch):
    from rag.contracts.llm_json import mask_payload
    _, runtime = enhanced
    monkeypatch.setattr(runtime, 'raw_candidates', lambda *args: pytest.fail('inference before validation'))
    cycle = []; cycle.append(cycle)
    for value in (['x'] * 2049, ['x'*100001, 'y'*100000], cycle):
        with pytest.raises(PIIUnavailable):
            mask_payload(value, pii.MaskState())


def test_registry_overflow_is_atomic(enhanced, monkeypatch):
    _, runtime = enhanced
    monkeypatch.setattr(runtime, 'MAX_REGISTRY', 1)
    state = pii.MaskState()
    with pytest.raises(PIIUnavailable):
        pii.mask_text('a@example.test b@example.test', state=state)
    assert not state._raw and not state.counts


def test_unmask_scans_new_output_before_restoring_own_state(enhanced):
    state = pii.MaskState(prefix='USER_')
    pii.mask_text('a@example.test', state=state)
    before = (dict(state._raw), dict(state.known), state.counts)
    output = state.unmask('[USER_EMAIL_1] và 0912345678')
    assert 'a@example.test' in output
    assert '0912345678' not in output
    assert '[SAFE_PHONE_1]' in output
    assert (dict(state._raw), dict(state.known), state.counts) == before
    assert state.unmask('[OTHER_EMAIL_1]') == '[OTHER_EMAIL_1]'


@pytest.mark.parametrize('prefix', ['SAFE_', 'safe_', 'SaFe_'])
def test_output_scan_namespace_cannot_restore_new_tokens_from_existing_safe_state(enhanced, prefix):
    state = pii.MaskState(prefix=prefix)
    pii.mask_text('0901234567', state=state)
    output = state.unmask('0912345678')
    assert '0912345678' not in output and '0901234567' not in output
    assert state.counts == {'phone':1}


def test_worker_bounds_queue_and_latches_late_result(enhanced):
    _, runtime = enhanced
    worker = runtime.ModelWorker()
    entered, release = threading.Event(), threading.Event()
    def operation():
        entered.set(); release.wait(1); return []
    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(worker.run, operation, time.monotonic()+.05, .2)
        assert entered.wait(1)
        time.sleep(.07)
        with pytest.raises(PIIUnavailable) as error:
            worker.run(lambda: [], time.monotonic()+1, .1)
        assert error.value.reason == 'worker_unready'
        release.set()
        with pytest.raises(PIIUnavailable): first.result()
    assert not worker.status()['ready']


def test_worker_model_failure_is_safe_and_unready(enhanced):
    _, runtime = enhanced
    worker = runtime.ModelWorker()
    def fail(): raise RuntimeError('synthetic raw SDK value')
    with pytest.raises(PIIUnavailable) as error:
        worker.run(fail, time.monotonic()+1, .1)
    assert error.value.reason == 'worker_unready'
    assert 'SDK' not in str(error.value)
    assert not worker.status()['ready']


def test_cpu_deadline_exception_latches_unready(enhanced, monkeypatch):
    cfg, runtime = enhanced
    worker = runtime.ModelWorker()
    monkeypatch.setattr(runtime, '_worker', worker)
    # Advance only the runtime's clock: Windows monotonic ticks can be coarser
    # than this deadline, so a short wall-clock sleep is not deterministic.
    clock = [100.0]
    monkeypatch.setattr(runtime, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    with pytest.raises(PIIUnavailable) as error:
        with runtime.payload_scope(replace(cfg, inference_timeout=.001)):
            clock[0] += .002
            raise PIIUnavailable()
    assert error.value.reason == 'worker_unready'
    assert not worker.status()['ready']


def test_worker_allows_only_two_pending_calls(enhanced):
    _, runtime = enhanced
    worker = runtime.ModelWorker()
    entered, release = threading.Event(), threading.Event()
    def first_operation():
        entered.set(); release.wait(1); return []
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(worker.run, first_operation, time.monotonic()+2, 1.)
        assert entered.wait(1)
        pending = [pool.submit(worker.run, lambda: [], time.monotonic()+2, 1.) for _ in range(2)]
        for _ in range(100):
            if worker.status()['queued'] == 2: break
            time.sleep(.001)
        assert worker.status()['queued'] == 2
        with pytest.raises(PIIUnavailable) as error:
            worker.run(lambda: [], time.monotonic()+2, 1.)
        assert error.value.reason == 'queue_busy'
        release.set(); assert first.result() == []
        assert all(future.result() == [] for future in pending)


def test_rerank_preflights_instruction_and_state_as_one_payload(enhanced, monkeypatch):
    from rag.retrieve.rerank import JevReranker
    _, runtime = enhanced
    calls = []
    client = SimpleNamespace(system_one=lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(runtime, 'raw_candidates', lambda *args: pytest.fail('must preflight full pair'))
    reranker = JevReranker(instructions='x'*110000, client=client, question=object(), max_workers=1)
    chunk = SimpleNamespace(section='', text='x'*110000)
    with pytest.raises(PIIUnavailable): reranker.score_pairs('query', [chunk])
    assert calls == []


def test_rerank_uses_one_masking_deadline_and_fresh_safe_question(enhanced, monkeypatch):
    from rag.retrieve.rerank import JevReranker
    _, runtime = enhanced
    deadlines, calls = [], []
    def detect(text, config):
        deadlines.append(runtime._deadline.get()); return []
    monkeypatch.setattr(runtime, 'raw_candidates', detect)
    monkeypatch.setitem(sys.modules, 'typesafe_sdk', SimpleNamespace(
        Noul=lambda **kwargs: SimpleNamespace(**kwargs)))
    def system_one(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(answers={'relevant':SimpleNamespace(noul=.8)})
    stale_question = object()
    reranker = JevReranker(instructions='Contact a@example.test',
        client=SimpleNamespace(system_one=system_one), question=stale_question, max_workers=1)
    assert reranker.score_pairs('query', [SimpleNamespace(section='', text='0912345678')]) == [.8]
    assert len(deadlines) == 2 and deadlines[0] is not None and len(set(deadlines)) == 1
    assert calls[0]['questions']['relevant'] is not stale_question
    assert 'a@example.test' not in calls[0]['questions']['relevant'].instructions
    assert '0912345678' not in calls[0]['state']
