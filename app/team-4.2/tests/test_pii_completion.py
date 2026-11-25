"""Field completion and exact-repeat propagation with independent synthetic examples."""
import pytest

from rag.quality.pii_candidates import Candidate
from rag.quality.pii_detection import PIIConfig
from rag.quality.pii_recognizers import recognize
from rag.quality.pii_resolver import resolve, resolve_text
from rag.quality.pii_views import MappedView


def model(text, value, label='FIRSTNAME', score=.95):
    start = text.index(value)
    return Candidate(start, start+len(value), label,
                     {'FIRSTNAME': 'name', 'EMAIL': 'email', 'PHONE': 'phone', 'STREET': 'address'}[label],
                     'model', score)


def spans(text, result):
    return [(text[s.start:s.end], s.kind) for s in result.mask_spans]


def test_bounded_field_repairs_model_kind_and_overextended_span():
    text = 'Email: hoa@example.org; public note'
    fields = recognize(MappedView.nfc(text)).fields
    over = Candidate(7, len(text), 'FIRSTNAME', 'name', 'model', .99)
    assert spans(text, resolve(text, [over], fields=fields)) == [('hoa@example.org', 'email')]


def test_one_model_span_cannot_join_two_distinct_fields():
    text = 'EMAIL: hoa@example.org; PHONE: 0912345678'
    fields = recognize(MappedView.nfc(text)).fields
    over = Candidate(7, len(text), 'FIRSTNAME', 'name', 'model', .99)
    assert spans(text, resolve(text, [over], fields=fields)) == [
        ('hoa@example.org', 'email'), ('0912345678', 'phone')]


def test_partial_model_name_completes_lowercase_bounded_name():
    text = 'Họ tên: nguyễn thị thu hà; ghi chú công khai'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [model(text, 'thu')])
    assert spans(text, result) == [('nguyễn thị thu hà', 'name')]


def test_partial_address_completes_only_inside_own_field():
    text = 'Địa chỉ: 27 nguyễn du, hà nội; Ghi chú: giao vào buổi sáng'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [model(text, 'nguyễn du', 'STREET')])
    assert spans(text, result) == [('27 nguyễn du, hà nội', 'address')]


def test_weak_model_evidence_does_not_establish_lowercase_name_field():
    from rag.quality.pii_detection import PIIUnavailable
    text = 'Họ tên: vui lòng điền thông tin'
    with pytest.raises(PIIUnavailable):
        resolve_text(text, PIIConfig(), candidate_provider=lambda _: [model(text, 'thông tin', score=.2)])


def test_exact_repeat_is_shared_by_resolver_and_serving_logic():
    text = 'BANKACCOUNT: 12345678901; Copy: 12345678901; longer: 9123456789012'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(text, result) == [('12345678901', 'bank'), ('12345678901', 'bank')]


def test_short_numeric_secret_does_not_propagate_to_unrelated_legal_number():
    text = 'PIN: 2027; Năm áp dụng 2027.'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(text, result) == [('2027', 'pin')]


def test_email_repeat_must_not_match_inside_another_email():
    text = 'a@example.org; other: xa@example.org; again: a@example.org'
    candidate = Candidate(0, len('a@example.org'), 'EMAIL', 'email', 'model', .99)
    result = resolve(text, [candidate])
    assert spans(text, result) == [('a@example.org', 'email'), ('a@example.org', 'email')]


def test_repeat_does_not_cross_a_different_typed_field():
    text = 'BANKACCOUNT: 12345678901; PHONE: "12345678901"'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(text, result) == [('12345678901', 'bank'), ('12345678901', 'phone')]


def test_key_value_table_repairs_type_even_if_model_thinks_card():
    text = '| Trường | Giá trị |\n|---|---|\n| IMEI | 490154203237518 |'
    partial = Candidate(text.index('490'), text.index('490')+15, 'CREDITCARD', 'credit_card', 'model', .99)
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [partial])
    assert spans(text, result) == [('490154203237518', 'imei')]


def test_confirmed_bank_repairs_wrong_type_of_exact_repeat():
    text = 'BANKACCOUNT: 12345678901; copy: 12345678901'
    start = text.rindex('12345678901')
    partial = Candidate(start, start+5, 'PASSWORD', 'password', 'model', .99)
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [partial])
    assert spans(text, result) == [('12345678901', 'bank'), ('12345678901', 'bank')]


def test_url_completion_does_not_swallow_next_sentence_or_quote():
    text = 'URL: «https://sample.org/private»; copy: https://sample.org/private. Public note.'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(text, result) == [('https://sample.org/private', 'url'), ('https://sample.org/private', 'url')]


def test_ambiguous_identity_does_not_type_unanchored_repeats():
    text = 'USERNAME: "hoa_2048"; ACCOUNTNAME: "hoa_2048"; copy: hoa_2048'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(text, result) == [('hoa_2048', 'username'), ('hoa_2048', 'account_name')]


def test_ingest_known_pass_does_not_propagate_pin_into_year(enhanced):
    from rag.quality import pii
    state = pii.MaskState()
    first = pii.mask_text('PIN: 2027; Năm áp dụng 2027.', state=state)
    final, count = state.mask_known(first.masked_text)
    assert final == first.masked_text and count == 0
    assert 'Năm áp dụng 2027.' in final


def test_ingest_known_pass_preserves_typed_conflicts_and_trust(enhanced):
    from rag.quality import pii
    state = pii.MaskState()
    pii.mask_text('BANKACCOUNT: 12345678901', state=state)
    conflict, count = state.mask_known('PHONE: "12345678901"')
    assert count == 0 and conflict == 'PHONE: "12345678901"'
    final, count = state.mask_known('Copy: 12345678901')
    assert count == 1 and '12345678901' not in final
    assert state.mask_known(final) == (final, 0)


def test_weak_model_value_is_masked_but_never_becomes_repeat_seed(enhanced, monkeypatch):
    from rag.quality import pii, pii_runtime as runtime
    text = 'Reference 12345678901; copy: 12345678901'
    start = text.index('12345678901')
    weak = Candidate(start, start+11, 'BANKACCOUNT', 'bank', 'model', .7)
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, cfg: [weak])
    state = pii.MaskState()
    result = pii.mask_text(text, state=state)
    assert len(result.spans) == 1
    assert 'copy: 12345678901' in result.masked_text
    assert '12345678901' not in state.known
    assert state.mask_known(result.masked_text) == (result.masked_text, 0)


def test_repeat_never_reenters_a_trusted_placeholder(enhanced):
    from rag.quality import pii
    state = pii.MaskState()
    text = 'Số tài khoản của tôi là 12345678901; copy 12345678901'
    masked = pii.mask_text(text, state=state)
    assert '12345678901' not in masked.masked_text
    assert state.unmask(masked.masked_text) == text
    assert pii.mask_text(masked.masked_text, state=state).masked_text == masked.masked_text


@pytest.fixture
def enhanced(monkeypatch):
    from rag.quality import pii_runtime as runtime
    config = PIIConfig(backend='hybrid', model_dir='sealed', enhancement='structured-v1',
                       thresholds_file='unused', thresholds_sha256='a'*64)
    monkeypatch.setattr(PIIConfig, 'from_env', classmethod(lambda cls, env=None: config))
    artifact = type('Artifact', (), {'thresholds': {}})()
    monkeypatch.setattr(runtime, 'effective_policy', lambda _: ('completion-test-policy', artifact))
    monkeypatch.setattr(runtime, 'raw_candidates', lambda text, cfg: [])
