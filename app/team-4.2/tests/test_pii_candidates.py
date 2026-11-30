"""Raw candidate contracts; all inputs are synthetic and preserve source offsets."""
from dataclasses import FrozenInstanceError, fields
from types import SimpleNamespace
import unicodedata

import pytest

from rag.quality.pii_candidates import Candidate, decode_entities, merge_candidates, validate_candidates
from rag.quality.pii_detection import LABELS, LocalModelDetector, PIIConfig, PIIUnavailable, get_model_detector


def test_raw_name_components_survive_until_resolution():
    out = decode_entities('Đỗ An', [(0, 2), (3, 5)], [1, 2], [.9, .8],
                          {1: 'B-LASTNAME', 2: 'B-FIRSTNAME'})
    assert [(e.start, e.end, e.raw_label) for e in out] == [(0, 2, 'LASTNAME'), (3, 5, 'FIRSTNAME')]
    assert [e.kind for e in out] == ['name', 'name']


@pytest.mark.parametrize('score', [.8, .9])
def test_duplicate_rules_retain_all_controlled_provenance(score):
    a = Candidate(0, 2, 'PHONE', 'phone', 'rules', .8, ('format',), ('structured_rule',))
    b = Candidate(0, 2, 'PHONE', 'phone', 'rules', score, ('context',), ('context_rule',))
    c, = merge_candidates('ab', [a, b])
    assert c.score == max(.8, score)
    assert set(c.evidence) == {'format', 'context'}
    assert set(c.reason_codes) == {'structured_rule', 'context_rule'}


def test_candidate_is_frozen_and_has_no_raw_value():
    c = Candidate(0, 2, 'LASTNAME', 'name', 'model')
    assert 'value' not in {f.name for f in fields(c)} and c.score == 1
    with pytest.raises(FrozenInstanceError):
        c.start = 1


@pytest.mark.parametrize('label', list(LABELS))
def test_all_recognized_labels_preserved_without_policy_or_threshold(label):
    c, = decode_entities('ab', [(0, 2)], [1], [.01], {1: 'B-'+label})
    assert c.raw_label == label and c.kind == LABELS[label] and c.score == .01


@pytest.mark.parametrize('label,kind', [('CCCD', 'cccd'), ('CMND', 'cmnd'), ('MST', 'mst')])
def test_rule_only_labels_are_valid_candidates(label, kind):
    assert validate_candidates('ab', [Candidate(0, 2, label, kind, 'rules')])


def test_b_only_subwords_join_i_whitespace_joins_and_o_breaks():
    labels = {0: 'O', 1: 'B-PASSWORD', 2: 'I-PASSWORD'}
    out = decode_entities('ab cd ef', [(0, 1), (1, 2), (3, 5), (5, 6), (6, 8)],
                          [1, 1, 2, 0, 2], [.9, .8, .7, 1, .6], labels)
    assert [(c.start, c.end, c.score) for c in out] == [(0, 5, .7), (6, 8, .6)]
    separated = decode_entities('ab cd', [(0, 2), (3, 5)], [1, 1], [.9, .8], labels)
    assert len(separated) == 2


def test_duplicate_windows_max_score_then_overlapping_union_min_score():
    def c(a, b, score, label='PERSON'):
        return Candidate(a, b, label, LABELS[label], 'model', score)
    merged = merge_candidates('abcdef', [c(0, 3, .7), c(0, 3, .9), c(2, 5, .8),
                                         c(5, 6, .9), c(0, 3, .95, 'FIRSTNAME')])
    assert [(s.start, s.end, s.raw_label, s.score) for s in merged] == [
        (0, 3, 'FIRSTNAME', .95), (0, 5, 'PERSON', .8), (5, 6, 'PERSON', .9)]


@pytest.mark.parametrize('changes', [dict(start=-1), dict(end=0), dict(start=True),
    dict(raw_label='UNKNOWN'), dict(kind='email'), dict(score=float('nan')),
    dict(source='secret'), dict(evidence=('secret',)), dict(reason_codes=('secret',))])
def test_candidate_rejects_invalid_fields(changes):
    values = dict(start=0, end=2, raw_label='PERSON', kind='name', source='model')
    with pytest.raises(PIIUnavailable): Candidate(**(values | changes))


def test_candidate_text_bounds_checked():
    with pytest.raises(PIIUnavailable):
        validate_candidates('a', [Candidate(0, 2, 'PERSON', 'name', 'model')])


def test_special_tokens_do_not_contribute_confidence():
    c, = decode_entities('ab', [(0, 0), (0, 2), (0, 0)], [0, 1, 0],
                         [.01, .9, .01], {0: 'O', 1: 'B-PERSON'})
    assert c.score == .9


def test_duplicate_windows_max_then_overlap_union_min_only_same_label():
    def c(a, b, label, score): return Candidate(a, b, label, LABELS[label], 'model', score)
    out = merge_candidates('abcdefgh', [c(0, 3, 'PERSON', .5), c(0, 3, 'PERSON', .9),
                                       c(2, 5, 'PERSON', .7), c(3, 7, 'FIRSTNAME', .8)])
    assert [(x.start, x.end, x.raw_label, x.score) for x in out] == [(0, 5, 'PERSON', .7), (3, 7, 'FIRSTNAME', .8)]


def test_unicode_offsets_remain_in_given_coordinate_space():
    text = unicodedata.normalize('NFD', 'Đỗ An')
    end = text.index(' ')
    c, = decode_entities(text, [(0, end)], [1], [.9], {1: 'B-LASTNAME'})
    assert text[c.start:c.end] == unicodedata.normalize('NFD', 'Đỗ')


@pytest.mark.parametrize('offsets,ids,scores,labels', [
    ([(0, 2)], [1], [.9], {1: 'B-UNKNOWN'}),
    ([(0, 2)], [1], [.9], {1: 'X-PERSON'}),
    ([(0, 2)], [1], [float('nan')], {1: 'B-PERSON'}),
    ([(0, 2)], [1], [1.1], {1: 'B-PERSON'}),
    ([(-1, 2)], [1], [.9], {1: 'B-PERSON'}),
    ([(0, 4)], [1], [.9], {1: 'B-PERSON'}),
    ([(2, 1)], [1], [.9], {1: 'B-PERSON'}),
    ([(0, 2)], [9], [.9], {1: 'B-PERSON'}),
    ([(0, 2)], [], [.9], {1: 'B-PERSON'}),
])
def test_invalid_decoder_input_fails_closed(offsets, ids, scores, labels):
    with pytest.raises(PIIUnavailable):
        decode_entities('abc', offsets, ids, scores, labels)


def fake_detector(**changes):
    import torch
    cfg = PIIConfig(backend='model', model_dir='unused', **changes)
    detector = LocalModelDetector(cfg)
    class Tokenizer:
        model_max_length = 512
        model_input_names = ['input_ids']
        def __call__(self, text, **kwargs):
            assert kwargs['return_overflowing_tokens']
            return {'input_ids': [[0, 1], [2, 3]],
                    'offset_mapping': [[(0, 1), (1, 2)], [(2, 3), (3, 4)]]}
    class Model:
        config = SimpleNamespace(id2label={0: 'O', 1: 'B-AGE'}, max_position_embeddings=512)
        calls = 0
        def __call__(self, input_ids):
            self.calls += 1
            values = [[[9., 0.], [9., 0.]]] if self.calls == 1 else [[[9., 0.], [0., .1]]]
            return SimpleNamespace(logits=torch.tensor(values))
    detector._torch, detector._model, detector._tokenizer = torch, Model(), Tokenizer()
    return detector


def test_raw_window_tail_single_forward_and_no_threshold_or_legal_filter():
    detector = fake_detector(threshold=.99)
    c, = detector.detect_entities('abcd')
    assert (c.start, c.end, c.raw_label) == (3, 4, 'AGE') and .5 < c.score < .99
    assert detector._model.calls == 2


def test_raw_and_legacy_use_same_cached_worker():
    cfg = PIIConfig(backend='model', model_dir='unused')
    assert get_model_detector(cfg) is get_model_detector(cfg)


def test_raw_lock_input_and_gliner_limits():
    detector = fake_detector(queue_timeout=.01, max_chars=4)
    detector._lock.acquire()
    try:
        with pytest.raises(PIIUnavailable): detector.detect_entities('abcd')
    finally:
        detector._lock.release()
    with pytest.raises(PIIUnavailable): detector.detect_entities('abcde')
    detector = LocalModelDetector(PIIConfig(backend='model', model_dir='unused', model_kind='gliner2'))
    with pytest.raises(PIIUnavailable): detector.detect_entities('abc')
    assert detector._model is None


def test_raw_sdk_error_safe_and_lock_released(monkeypatch):
    detector = fake_detector()
    def broken(*args, **kwargs): raise RuntimeError('secret synthetic input')
    monkeypatch.setattr(detector, '_infer_entities', broken)
    with pytest.raises(PIIUnavailable) as exc: detector.detect_entities('abcd')
    assert 'secret' not in str(exc.value) and exc.value.__cause__ is None
    assert not detector._lock.locked()


@pytest.mark.parametrize('clock_values', [[0, 31], [0, 0, 31]])
def test_raw_deadline_checked_before_and_after_each_window(monkeypatch, clock_values):
    detector = fake_detector()
    ticks = iter(clock_values)
    monkeypatch.setattr('rag.quality.pii_detection.time.monotonic', lambda: next(ticks))
    with pytest.raises(PIIUnavailable): detector.detect_entities('abcd')
    assert detector._model.calls == len(clock_values)-2


def test_raw_window_budget_rejects_without_partial_result():
    detector = fake_detector()
    with pytest.raises(PIIUnavailable): detector._infer_entities('abcd', max_windows=1)
    assert detector._model.calls == 0
