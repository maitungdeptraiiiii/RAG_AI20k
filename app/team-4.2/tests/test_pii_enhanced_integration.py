"""Cross-component privacy fault injection, using synthetic values only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import threading
import traceback
from types import SimpleNamespace

import pytest

from rag.quality import pii, pii_detection as detection, pii_runtime as runtime
from rag.quality.pii_candidates import Candidate
from rag.quality.pii_detection import PIIConfig, PIIUnavailable

EMAIL = 'synthetic.person@example.test'
PHONE = '0912345678'
RAW_CANDIDATES = runtime.raw_candidates


@pytest.fixture
def enhanced(monkeypatch):
    cfg = PIIConfig(backend='hybrid', model_dir='sealed', enhancement='structured-v1',
                    thresholds_file='thresholds.json', thresholds_sha256='a'*64)
    current = [cfg]
    monkeypatch.setattr(PIIConfig, 'from_env', classmethod(lambda cls, env=None: current[0]))
    artifact = SimpleNamespace(thresholds={}, digest='a'*64)
    monkeypatch.setattr(runtime, 'effective_policy', lambda config: ('policy-a', artifact))
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, config: [])
    monkeypatch.setattr(runtime, '_worker', runtime.ModelWorker())
    def forbidden(*args, **kwargs):
        pytest.fail('Privacy regression attempted a network connection')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    return current


def llm_spy():
    from rag.generate.llm import LLMCache, OpenAIChatLLM
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=f'Liên hệ {PHONE}'))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    cache = LLMCache()
    return OpenAIChatLLM(client=client, retry_on=(), cache=cache), cache, calls


def cache_rows(cache):
    # Include cache keys and every stored value, not just response text.
    return cache._conn.execute('SELECT * FROM completions').fetchall()


def assert_safe_error(error):
    public = ''.join(traceback.format_exception(error)) + repr(error)
    assert EMAIL not in public and PHONE not in public
    assert 'synthetic SDK secret' not in public


def test_enhanced_llm_stream_scans_before_cache_and_publish(enhanced):
    llm, cache, calls = llm_spy()
    result = list(llm.stream('Contact '+EMAIL, 'Phone '+PHONE))
    assert len(result) == 1 and PHONE not in result[0]
    assert EMAIL not in json.dumps(calls) and PHONE not in json.dumps(calls)
    assert PHONE not in str(cache_rows(cache))
    assert list(llm.stream('Contact '+EMAIL, 'Phone '+PHONE)) == result
    assert len(calls) == 1


@pytest.mark.parametrize('fault', ['mapping', 'overflow'])
def test_contract_last_field_fault_rolls_back_and_never_calls_llm(enhanced, monkeypatch, fault):
    from rag.contracts.llm_json import ask_json
    calls = []
    state = pii.MaskState(prefix='HD_')
    pii.mask_text('Existing '+PHONE, state=state)
    before = (dict(state._raw), dict(state.known), state.counts)
    def detect(text, config):
        if text == 'LAST_METADATA':
            if fault == 'mapping':
                return [Candidate(0, len(text)+1, 'PHONE', 'phone', 'model', .99)]
            return (Candidate(0, 1, 'PHONE', 'phone', 'model', .99) for _ in range(20_001))
        return []
    monkeypatch.setattr(runtime, 'raw_candidates', detect)
    with pytest.raises(PIIUnavailable) as error:
        ask_json(SimpleNamespace(complete=lambda *args: calls.append(args)), 'system',
                 {'first': EMAIL, 'last': {'note': 'LAST_METADATA'}}, state)
    assert calls == [] and (dict(state._raw), dict(state.known), state.counts) == before
    assert_safe_error(error.value)


def two_window_detector(on_call):
    """Use the production window loop; model/encoding are deterministic test doubles."""
    import torch
    detector = detection.LocalModelDetector(PIIConfig(backend='model', model_dir='sealed'))
    class Tokenizer:
        model_max_length = 512
        model_input_names = ['input_ids']
        def __call__(self, text, **kwargs):
            return {'input_ids': [[0, 1], [2, 3]],
                    'offset_mapping': [[(0, 1), (1, 2)], [(2, 3), (3, 4)]]}
    class Model:
        config = SimpleNamespace(id2label={0:'O', 1:'B-PHONE'}, max_position_embeddings=512)
        calls = 0
        def __call__(self, **kwargs):
            self.calls += 1
            on_call(self.calls)
            return SimpleNamespace(logits=torch.tensor([[[0., 9.], [0., 9.]]]))
    detector._torch, detector._tokenizer, detector._model = torch, Tokenizer(), Model()
    return detector


def test_second_window_oom_blocks_stream_cache_and_latches_worker(enhanced, monkeypatch, caplog):
    import torch
    def on_call(number):
        if number == 2:
            raise torch.OutOfMemoryError('synthetic SDK secret '+EMAIL)
    detector = two_window_detector(on_call)
    monkeypatch.setattr(runtime, 'get_model_detector', lambda config: detector)
    monkeypatch.setattr(runtime, 'raw_candidates', RAW_CANDIDATES)
    llm, cache, calls = llm_spy()
    published = []
    with pytest.raises(PIIUnavailable) as error:
        published.extend(llm.stream('abcd', 'Contact '+EMAIL))
    assert detector._model.calls == 2
    assert calls == [] and cache_rows(cache) == [] and published == []
    assert error.value.reason == 'worker_unready'
    assert not runtime._worker.status()['ready']
    with pytest.raises(PIIUnavailable):
        llm.complete('abcd', 'retry')
    assert detector._model.calls == 2 and calls == []
    assert_safe_error(error.value)
    assert EMAIL not in caplog.text and PHONE not in caplog.text
    assert 'synthetic SDK secret' not in caplog.text


def test_deadline_after_first_window_never_launches_second_or_publishes(enhanced, monkeypatch):
    clock = [100.]
    def on_call(number):
        clock[0] = 101.
    detector = two_window_detector(on_call)
    monkeypatch.setattr(detection, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, config:
                        detector._infer_entities(text, deadline=100.5))
    llm, cache, calls = llm_spy()
    with pytest.raises(PIIUnavailable):
        list(llm.stream('abcd', 'query'))
    assert detector._model.calls == 1 and calls == [] and cache_rows(cache) == []


@pytest.mark.parametrize('provider', ['openai', 'jina'])
def test_embedding_last_item_fault_never_sends_or_caches_batch(enhanced, monkeypatch, provider):
    from rag.index.embedder import OpenAIEmbedder, JinaEmbedder, EmbeddingCache
    calls = []
    def detect(text, config):
        if text == 'LAST_ITEM':
            raise PIIUnavailable()
        return []
    monkeypatch.setattr(runtime, 'raw_candidates', detect)
    cache = EmbeddingCache()
    if provider == 'openai':
        client = SimpleNamespace(embeddings=SimpleNamespace(create=lambda **kw: calls.append(kw)))
        embedder = OpenAIEmbedder(dim=2, client=client, retry_on=(), cache=cache)
    else:
        embedder = JinaEmbedder(dim=2, api_key='synthetic', cache=cache,
                               post=lambda *args: calls.append(args))
    with pytest.raises(PIIUnavailable): embedder.embed([EMAIL, 'LAST_ITEM'])
    assert calls == []
    assert cache._conn.execute('SELECT COUNT(*) FROM embeddings').fetchone()[0] == 0


def test_table_last_metadata_mapping_fault_keeps_state_and_original(enhanced, monkeypatch):
    from rag.ingest.tables import ParsedTable, mask_table
    state = pii.MaskState()
    table = ParsedTable(headers=(('Email',),), rows=((EMAIL,),), notes=(),
                        source_name='source.txt', unit='LAST_UNIT')
    def detect(text, config):
        if text == 'LAST_UNIT':
            return [Candidate(0, len(text)+1, 'PHONE', 'phone', 'model')]
        return []
    monkeypatch.setattr(runtime, 'raw_candidates', detect)
    with pytest.raises(PIIUnavailable): mask_table(table, state)
    assert state.counts == {} and state._raw == {}
    assert table.rows == ((EMAIL,),) and table.unit == 'LAST_UNIT'


def test_replayed_trust_in_history_aborts_contract_before_egress(enhanced):
    from rag.contracts.llm_json import ask_json
    trusted = pii.mask_text('Phone '+PHONE).masked_text
    replay = runtime.TrustedText(str(trusted)+' '+EMAIL, trusted._issuer,
                                 trusted._claim, trusted._policy)
    state, calls = pii.MaskState(prefix='HD_'), []
    with pytest.raises(PIIUnavailable):
        ask_json(SimpleNamespace(complete=lambda *a: calls.append(a)), 'system',
                 {'history': [replay]}, state)
    assert calls == [] and state.counts == {}


def test_same_token_spelling_untrusted_json_value_is_not_exempt(enhanced):
    state = pii.MaskState(prefix='HD_')
    trusted = pii.mask_text('[USER_PHONE_'+PHONE+']', state=state).masked_text
    fake = '[USER_PHONE_'+PHONE+']'
    payload = runtime.mask_payload({'history': [trusted, fake]}, state)
    encoded = runtime.serialize_payload(payload, state)
    assert PHONE not in encoded
    assert pii.mask_text(encoded, state=state).masked_text == encoded
    # Ordinary concatenation drops provenance; replaying the former claim fails.
    replay = runtime.TrustedText(str(trusted)+fake, trusted._issuer,
                                 trusted._claim, trusted._policy)
    with pytest.raises(PIIUnavailable): pii.mask_text(replay, state=state)


def test_effective_policy_change_invalidates_session_and_cache_namespace(enhanced, monkeypatch):
    from rag.generate.llm import LLMCache
    from rag.index.embedder import EmbeddingCache
    state = pii.MaskState(prefix='USER_')
    pii.mask_text(EMAIL, state=state)
    before = (LLMCache.key('m', 0, []), EmbeddingCache.key('m', 'safe'))
    artifact = SimpleNamespace(thresholds={}, digest='b'*64)
    monkeypatch.setattr(runtime, 'effective_policy', lambda config: ('policy-b', artifact))
    after = (LLMCache.key('m', 0, []), EmbeddingCache.key('m', 'safe'))
    assert all(a != b for a, b in zip(before, after))
    with pytest.raises(PIIUnavailable): state.unmask('[USER_EMAIL_1]')
    with pytest.raises(PIIUnavailable): runtime.mask_query_history('query', [], state)


def test_manual_worker_latch_discards_late_native_result_before_egress(enhanced, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def detect(text, *, deadline=None):
        entered.set()
        assert release.wait(2)
        return []
    monkeypatch.setattr(runtime, 'get_model_detector', lambda config: SimpleNamespace(detect_entities=detect))
    monkeypatch.setattr(runtime, 'raw_candidates', RAW_CANDIDATES)
    llm, cache, calls = llm_spy()
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(llm.complete, 'system', 'Contact '+EMAIL)
        assert entered.wait(2)
        runtime._worker.latch()  # Model a watchdog/operator fault while native code is active.
        release.set()
        with pytest.raises(PIIUnavailable): result.result(timeout=2)
    assert calls == [] and cache_rows(cache) == []
    assert not runtime._worker.status()['ready']


def test_enhanced_graph_reference_removal_map_preserves_original_source(enhanced):
    text = 'Liên hệ '+EMAIL+'; xem Điều 2 của Luật này.'
    start = text.index('Điều 2')
    result = pii.mask_text(text)
    a, b = pii.mapped_span(result, start, start+len('Điều 2'))
    assert result.masked_text[a:b] == 'Điều 2' and a != start
    assert EMAIL not in result.masked_text


def agent_fixture():
    from rag.agent import AgentPipeline
    from rag.retrieve.context import ContextConfig
    from rag.schema import Chunk
    chunk = Chunk('c', 'd', 'source', None, None, 'Điều 1', 'Điều 1. Nội dung')
    baseline = SimpleNamespace(llm=SimpleNamespace(model_id='fake'),
        retriever=SimpleNamespace(capture_snapshot=lambda: (1, {'c': chunk})),
        condenser=SimpleNamespace(llm=SimpleNamespace(model_id='fake')),
        context_config=ContextConfig(fixed_k=1), top_k=1)
    return AgentPipeline(baseline)


def test_agent_sanitizes_query_history_before_condense(enhanced, monkeypatch):
    from rag.agent.contracts import ModelGateway, OutputError
    seen = []
    def capture(self, stage, system, payload, **kwargs):
        seen.append(payload)
        raise OutputError('Synthetic stop after observing sanitized payload')
    monkeypatch.setattr(ModelGateway, 'json', capture)
    trace = agent_fixture().ask_debug('Contact '+EMAIL,
        history=[{'query': EMAIL, 'answer': 'Call '+PHONE}])
    assert seen and EMAIL not in json.dumps(seen) and PHONE not in json.dumps(seen)
    assert EMAIL not in str(trace.agent) and PHONE not in str(trace.agent)


def test_agent_last_history_fault_emits_no_events_or_gateway_calls(enhanced, monkeypatch):
    from rag.agent.contracts import ModelGateway
    calls, events = [], []
    monkeypatch.setattr(ModelGateway, 'json', lambda *args, **kwargs: calls.append(kwargs))
    def detect(text, config):
        if text == 'LAST_HISTORY':
            raise PIIUnavailable()
        return []
    monkeypatch.setattr(runtime, 'raw_candidates', detect)
    state = pii.MaskState(prefix='USER_')
    with pytest.raises(PIIUnavailable):
        events.extend(agent_fixture().run_events('Contact '+EMAIL,
            history=[{'query': PHONE, 'answer': 'LAST_HISTORY'}], mask_state=state))
    assert calls == [] and events == [] and not state._raw


def test_explicit_concat_trust_does_not_exempt_same_untrusted_spelling(enhanced):
    from rag.quality.pii_views import concatenate
    state = pii.MaskState()
    state._pin(PIIConfig.from_env())
    # Simulate a verified artifact interval; identical client text has no claim.
    token = '[USER_PHONE_'+PHONE+']'
    trusted = runtime.issue_text(token, [(0, len(token))], state, state._policy)
    joined, claim = concatenate([(str(trusted), trusted._claim), (' '+token, None)],
                                trusted._issuer, state._policy)
    mapped = runtime.TrustedText(joined, trusted._issuer, claim, state._policy)
    result = pii.mask_text(mapped, state=state)
    assert result.masked_text.startswith(token+' ')
    assert PHONE not in result.masked_text[len(token):]
    assert state.counts == {'phone': 1}


def test_enhanced_graph_builder_keeps_references_and_raw_source(enhanced, tmp_path):
    from rag.legal.graph.build import build_legal_graph, validate
    from rag.legal.store import LegalStore
    from rag.legal.service import LegalService
    helper = Path(__file__).with_name('test_legal_service.py')
    spec = importlib.util.spec_from_file_location('enhanced_pii_legal_fixture', helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = ('Điều 1. Liên hệ\nEmail: '+EMAIL+'; xem Điều 2 của Luật này.\n'
           'Điều 2. Phạm vi\nNgười lao động có quyền.')
    path = tmp_path/'law.txt'
    path.write_text(raw, encoding='utf-8')
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    seed = module.make_service(tmp_path/'fixture')
    document = replace(seed.store.documents()[0], raw_text_path=str(path), title='Luật minh họa',
                       document_key='luat:1/2020/QH14', doc_number='1/2020/QH14')
    store = LegalStore(tmp_path/'store.sqlite')
    store.upsert_document(document)
    LegalService(store, now=lambda: datetime(2026, 11, 17, tzinfo=timezone.utc)).build_all()
    graph = build_legal_graph(store, snapshot_id='enhanced-pii-synthetic')
    assert graph.report['pii_fingerprint'] == 'policy-a'
    assert EMAIL not in json.dumps([node.props for node in graph.nodes], ensure_ascii=False)
    assert not [error for error in validate(graph, store) if error.startswith('ref_raw_mismatch')]
    refs = [edge for edge in graph.edges if edge.type == 'REFERS_TO']
    assert refs and any(edge.props['offset'] != edge.props['source_offset'] for edge in refs)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
