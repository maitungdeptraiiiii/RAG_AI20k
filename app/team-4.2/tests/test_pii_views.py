import json
import unicodedata
from dataclasses import FrozenInstanceError, replace

import pytest

from rag.quality.pii_detection import PIIUnavailable
from rag.quality.pii_views import MappedView, TrustIssuer, concatenate, serialize_json_strings


def test_nfc_original_coordinates():
    original = 'Ngo\u0323c'
    view = MappedView.nfc(original)
    assert view.text == 'Ngọc'
    assert view.source_text == original
    assert view.project(2, 3) == (2, 4)
    assert original not in repr(view)


@pytest.mark.parametrize('original', ['a', 'Ngo\u0323c', '\u1100\u1161\u11a8', '\u0344',
    '👩🏽\u200d💻', '🇻🇳', 'a\u0315\u0300', '\r\n', 'é e\u0301', '𝄞\U0010ffff', ''])
def test_unicode_corpus(original):
    view = MappedView.nfc(original)
    assert view.text == unicodedata.normalize('NFC', original)
    assert len(view.source_intervals) == len(view.text)
    for i in range(len(view.text)):
        start, end = view.project(i, i + 1)
        assert 0 <= start < end <= len(original)
    if view.text:
        assert view.project(0, len(view.text)) == (0, len(original))


@pytest.mark.parametrize('value', ['\ud800', 'a\udfff', 'x' * 200001, '😀' * 200001, 123],
                         ids=['high-surrogate', 'low-surrogate', 'char-overflow', 'byte-overflow', 'non-text'])
def test_invalid_source_is_safe(value):
    with pytest.raises(PIIUnavailable) as exc:
        MappedView.nfc(value)
    assert str(value) not in str(exc.value)


@pytest.mark.parametrize('text,mapping', [('ab', ((1, 2), (0, 1))), ('ab', ((0, 1),)),
    ('a', ((-1, 1),)), ('b', ((0, 3),)), ('ab', ((0, 2), (1, 2))),
    ('x', ((0, 1),)), ('a', ((True, 1),))])
def test_invalid_maps(text, mapping):
    with pytest.raises(PIIUnavailable):
        MappedView('ab', text, mapping)


@pytest.mark.parametrize('start,end', [(-1, 1), (1, 0), (0, 4), (0, 0), (True, 1)])
def test_bad_projection(start, end):
    with pytest.raises(PIIUnavailable):
        MappedView.nfc('abc').project(start, end)


def test_compact_field_preserves_global_nfd_offsets():
    view = MappedView.nfc('Ngo\u0323c: 0 9 1 2; end')
    compact = view.compact(6, 13, mode='numeric', field_kind='phone')
    assert compact.text == '0912'
    assert compact.project(0, 4) == (7, 14)
    assert view.subview(6, 13).text == '0 9 1 2'


def test_compact_email():
    view = MappedView.nfc('x: a @ b . vn')
    compact = view.compact(3, len(view.text), mode='email', field_kind='email')
    assert compact.text == 'a@b.vn'
    assert compact.project(0, len(compact.text)) == (3, len(view.source_text))


@pytest.mark.parametrize('text', ['123\n456', '123;456', '1.000.000', '12/11/2026',
    '12-11-2026', '123 abc 456', '[USER_PHONE_0912345678]', '123\r456', '123\u00a0456'])
def test_compact_does_not_cross_unrelated_boundaries(text):
    view = MappedView.nfc(text)
    with pytest.raises(PIIUnavailable):
        view.compact(0, len(text), mode='numeric', field_kind='phone')
    assert view.text == text


def test_compact_is_explicit_and_bounded():
    view = MappedView.nfc('1' * 1025)
    with pytest.raises(PIIUnavailable):
        view.subview(0, 1025)
    for mode, kind in [('password', 'password'), ('numeric', 'password'), ('email', 'phone')]:
        with pytest.raises(PIIUnavailable):
            view.compact(0, 10, mode=mode, field_kind=kind)


def test_interval_trust_not_token_shape_or_string():
    token = '[USER_PHONE_0912345678]'
    text = token + ' ' + token
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue(text, ((0, len(token)),), 'whole-policy')
    assert issuer.verify(text, claim, 'whole-policy') == ((0, len(token)),)
    view = MappedView.nfc(text)
    assert view.trusted_intervals(claim, issuer, 'whole-policy') == ((0, len(token)),)
    assert view.trusted_intervals(None, issuer, 'whole-policy') == ()
    assert token not in repr(claim)
    assert token not in repr(issuer)
    assert token not in repr(view)


def test_trust_propagates_nfd_offsets_and_subview():
    text = 'Ngo\u0323c [DOC_PHONE_1]'
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue(text, ((6, len(text)),), 'p')
    view = MappedView.nfc(text)
    assert view.trusted_intervals(claim, issuer, 'p') == ((5, len(view.text)),)
    child = view.subview(5, len(view.text))
    assert child.trusted_intervals(claim, issuer, 'p') == ((0, len(child.text)),)


def test_trust_rejects_replay_forgery_stale_policy_and_rebinding():
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue('[USER_PHONE_1]', ((0, 14),), 'p')
    for text, current_claim, current_issuer, policy in [
        ('[USER_PHONE_2]', claim, issuer, 'p'),
        ('[USER_PHONE_1]', claim, issuer, 'new'),
        ('[USER_PHONE_1]', claim, TrustIssuer(object(), object()), 'p'),
        ('[USER_PHONE_1]', {'intervals': [[0, 14]], 'trusted': True}, issuer, 'p'),
    ]:
        with pytest.raises(PIIUnavailable):
            current_issuer.verify(text, current_claim, policy)


def test_concat_history_and_json_explicit_rebinding():
    issuer = TrustIssuer(object(), object())
    token = '[USER_PHONE_1]'
    claim = issuer.issue(token, ((0, len(token)),), 'p')
    text, bound = concatenate([(token, claim), (' ' + token, None)], issuer, 'p')
    assert issuer.verify(text, bound, 'p') == ((0, len(token)),)
    with pytest.raises(PIIUnavailable):
        issuer.verify(text, claim, 'p')
    encoded, serialized_claim = serialize_json_strings([('é "' + token, None), (text, bound)], issuer, 'p')
    assert json.loads(encoded) == ['é "' + token, text]
    intervals = issuer.verify(encoded, serialized_claim, 'p')
    assert len(intervals) == 1
    assert encoded[intervals[0][0]:intervals[0][1]] == token
    assert intervals[0][0] == encoded.rfind(token, 0, encoded.rfind(token))


def test_serialization_maps_escapes_inside_trusted_interval():
    issuer = TrustIssuer(object(), object())
    text = 'é"\n'
    claim = issuer.issue(text, ((0, len(text)),), 'p')
    encoded, bound = serialize_json_strings([(text, claim)], issuer, 'p')
    assert issuer.verify(encoded, bound, 'p') == ((2, len(encoded) - 2),)


def test_partial_grapheme_trust_is_rejected():
    issuer = TrustIssuer(object(), object())
    text = 'o\u0323'
    claim = issuer.issue(text, ((0, 1),), 'p')
    with pytest.raises(PIIUnavailable):
        MappedView.nfc(text).trusted_intervals(claim, issuer, 'p')


def test_exact_input_limits_and_immutable_metadata():
    view = MappedView.nfc('😀' * 200000)
    assert len(view.source_text.encode('utf-8')) == 800000
    with pytest.raises(FrozenInstanceError):
        view.text = 'changed'


def test_one_to_many_projection_and_ambiguous_slice():
    view = MappedView.nfc('\u0344')
    assert view.text == '\u0308\u0301'
    assert view.project(0, 1) == view.project(1, 2) == (0, 1)
    with pytest.raises(PIIUnavailable):
        view.subview(0, 1)


def test_tampered_capability_is_safe():
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue('abc', ((0, 1),), 'p')
    for altered in [replace(claim, signature={}), replace(claim, intervals=((0, 2),)),
                    replace(claim, digest=b'x' * 32), replace(claim, intervals=((1, 0),))]:
        with pytest.raises(PIIUnavailable):
            issuer.verify('abc', altered, 'p')


def test_transform_overflow_is_rejected_not_truncated():
    issuer = TrustIssuer(object(), object())
    for transform, parts in [(concatenate, [('a' * 100001, None)] * 2),
                             (serialize_json_strings, [('é' * 40000, None)])]:
        with pytest.raises(PIIUnavailable):
            transform(parts, issuer, 'p')


def test_deterministic_generated_unicode_projection():
    alphabet = ['a', 'o\u0323', 'e\u0301', '\u1100\u1161', '\u0344', '👩🏽\u200d💻', '🇻🇳', ';', '\n']
    for step in range(1, 19):
        text = ''.join(alphabet[(i * step + step) % len(alphabet)] for i in range(23))
        view = MappedView.nfc(text)
        assert view.text == unicodedata.normalize('NFC', text)
        assert all(a[0] <= b[0] and a[1] <= b[1]
                   for a, b in zip(view.source_intervals, view.source_intervals[1:]))
        for end in range(1, len(view.text) + 1):
            start, stop = view.project(0, end)
            assert start == 0 and stop <= len(text)


def test_no_cross_issuer_replay_even_with_same_identities():
    state, artifact = object(), object()
    issuer = TrustIssuer(state, artifact)
    claim = issuer.issue('abc', ((0, 3),), 'p')
    with pytest.raises(PIIUnavailable):
        TrustIssuer(state, artifact).verify('abc', claim, 'p')


def test_email_compact_explicit_offsets():
    original = 'email: a + b @ e x . c o m; next'
    view = MappedView.nfc(original)
    end = original.index(';')
    compact = view.compact(7, end, mode='email', field_kind='email')
    assert compact.text == 'a+b@ex.com'
    assert compact.project(0, len(compact.text)) == (7, end)


@pytest.mark.parametrize('mode,kind', [('numeric', []), ([], 'phone'), ('email', {})])
def test_malformed_compact_modes_are_safe(mode, kind):
    with pytest.raises(PIIUnavailable):
        MappedView.nfc('123').compact(0, 3, mode=mode, field_kind=kind)


def test_tabs_are_table_boundaries():
    view = MappedView.nfc('0912\t123456')
    with pytest.raises(PIIUnavailable):
        view.compact(0, len(view.text), mode='numeric', field_kind='phone')


def test_cvv_explicit_numeric_field():
    view = MappedView.nfc('cvv: 1 2 3')
    compact = view.compact(5, len(view.text), mode='numeric', field_kind='cvv')
    assert compact.text == '123'
    assert compact.project(0, 3) == (5, 10)
