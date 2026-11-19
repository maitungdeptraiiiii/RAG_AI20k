import unicodedata

import pytest

from rag.quality.pii_candidates import Candidate, RAW_KINDS
from rag.quality.pii_detection import PIIConfig, PIIUnavailable
from rag.quality.pii_recognizers import PrivateField, recognize
from rag.quality.pii_views import MappedView, TrustIssuer
from rag.quality.pii_resolver import prepare_text, resolve, resolve_text


def candidate(text, value, label, score=.99, source='model', evidence=()):
    start = text.index(value)
    return Candidate(start, start + len(value), label, RAW_KINDS[label], source, score, evidence)


def spans(result):
    return [(s.start, s.end, s.kind) for s in result.mask_spans]


@pytest.mark.parametrize('text', ['Ngày hiệu lực: 01/02/2028', 'Ngày ban hành: 01/02/2028',
                                  'Hiệu lực từ: 01/02/2028', 'Ban hành: 01/02/2028',
                                  '{"date":"01/02/2028"}', 'date: 01/02/2028'])
def test_public_date_does_not_become_dob(text):
    assert not resolve(text, [candidate(text, '01/02/2028', 'DATEOFBIRTH')]).mask_spans


@pytest.mark.parametrize('cue', ['update', 'candidate'])
def test_public_date_cue_requires_a_word_boundary(cue):
    text = cue + ': 01/02/1990'
    assert spans(resolve(text, [candidate(text, '01/02/1990', 'DATEOFBIRTH')])) == [
        (text.index('01/02/1990'), len(text), 'dob')]


@pytest.mark.parametrize('text', ['{"date":"01/02/2028"}', 'DATE: "01/02/2028"',
                                  'DATE|PASSWORD\n01/02/2028|safe-secret'])
@pytest.mark.parametrize('value', ['01/02/2028', '2028'])
def test_public_date_field_rejects_dob_full_value_and_fragment(text, value):
    found = recognize(MappedView.nfc(text))
    item = candidate(text, value, 'DATEOFBIRTH')
    result = resolve(text, [item], fields=found.fields)
    assert all(span.kind != 'dob' for span in result.mask_spans)
    assert all(span.kind != 'dob' for span in resolve_text(
        text, PIIConfig(), candidate_provider=lambda _: [item]).mask_spans)


def test_dob_fragment_keeps_own_field_and_does_not_borrow_neighbor_date_evidence():
    text = '{"date":"01/02/2028","dob":"01/02/1990","value":"01/02/1991"}'
    found = recognize(MappedView.nfc(text))
    items = [candidate(text, value, 'DATEOFBIRTH') for value in ('2028', '1990', '1991')]
    result = resolve(text, items, fields=found.fields)
    assert {text[span.start:span.end] for span in result.mask_spans} == {'01/02/1990', '1991'}


@pytest.mark.parametrize('cue', ['date', 'Ngày hiệu lực', 'Hiệu lực từ', 'Ban hành'])
def test_unquoted_public_date_fragments_use_only_own_date_value(cue):
    text = cue + ': 01/02/2028; Ngày sinh: "01/02/1990"'
    found = recognize(MappedView.nfc(text))
    items = [candidate(text, value, 'DATEOFBIRTH') for value in ('2028', '1990')]
    result = resolve(text, items, fields=found.fields)
    assert {text[span.start:span.end] for span in result.mask_spans} == {'01/02/1990'}


@pytest.mark.parametrize('label', ['CITY', 'COUNTY', 'STATE', 'ZIPCODE', 'LOCATION'])
def test_legal_coarse_location_needs_own_private_address_context(label):
    public = 'Luật áp dụng tại Hà Nội'
    assert not resolve(public, [candidate(public, 'Hà Nội', label)]).mask_spans
    assert resolve(public, [candidate(public, 'Hà Nội', label)], entity_policy='all').mask_spans
    private = 'Luật: đừng che. Địa chỉ: Hà Nội'
    assert resolve(private, [candidate(private, 'Hà Nội', label)]).mask_spans
    neighbor = 'Địa chỉ: "12 ABC"; Luật áp dụng tại Hà Nội'
    assert not resolve(neighbor, [candidate(neighbor, 'Hà Nội', label)]).mask_spans


def test_bounded_private_address_accepts_coarse_location_without_inline_cue():
    text = 'Hà Nội'
    private = PrivateField(0, len(text), 0, len(text), 'ADDRESS', 'address', 'table_cell')
    assert spans(resolve(text, [candidate(text, text, 'CITY')], fields=[private])) == [(0, len(text), 'address')]


def test_birthdate_cue_is_local_and_law_is_not_whitelist():
    text = 'Luật mới. Ngày sinh: "01/02/1990"; date: "01/02/2028"'
    found = recognize(MappedView.nfc(text))
    result = resolve(text, [*found.candidates, candidate(text, '01/02/2028', 'DATEOFBIRTH')], fields=found.fields)
    assert spans(result) == [(text.index('01/02/1990'), text.index('01/02/1990') + 10, 'dob')]


@pytest.mark.parametrize('value', ['1', '.', '1 000 000', '01/02/2028'])
def test_amount_date_wrong_card_class(value):
    text = 'AMOUNT: ' + value
    assert not resolve(text, [candidate(text, value, 'CREDITCARD')]).mask_spans


@pytest.mark.parametrize('cue', ['AMOUNT', 'date', 'Giá trị', 'value'])
@pytest.mark.parametrize('quoted', [False, True])
def test_complete_private_pan_is_protected_despite_preserved_or_generic_cue(cue, quoted):
    value = '4111111111111111'
    text = cue + ': ' + ('"' + value + '"' if quoted else value)
    items = [candidate(text, value, 'CREDITCARD'), candidate(text, value, 'AMOUNT')]
    found = recognize(MappedView.nfc(text))
    result = resolve(text, items, fields=found.fields)
    assert spans(result) == [(text.index(value), text.index(value) + len(value), 'credit_card')]
    composed = resolve_text(text, PIIConfig(), candidate_provider=lambda _: items)
    assert spans(composed) == spans(result)


def test_dob_cue_in_another_field_does_not_authorize_public_date():
    text = 'Ngày sinh: "01/02/1990"; Hiệu lực từ: "01/02/1990"; luật'
    first, second = text.index('01/02/1990'), text.rindex('01/02/1990')
    items = [Candidate(start, start + 10, 'DATEOFBIRTH', 'dob', 'model', .99)
             for start in (first, second)]
    found = recognize(MappedView.nfc(text))
    assert spans(resolve(text, items, fields=found.fields)) == [(first, first + 10, 'dob')]


def test_rejected_card_does_not_reject_other_private_candidate():
    text = 'AMOUNT: 12345678'
    result = resolve(text, [candidate(text, '12345678', 'CREDITCARD'), candidate(text, '12345678', 'PASSWORD')])
    assert spans(result) == [(8, 16, 'password')]


@pytest.mark.parametrize('label,value', [('CREDITCARD', '4111111111111112'), ('IBAN', 'GB83WEST12345698765432'),
                                         ('BIRTHDATE', '31/02/1990'), ('PASSWORD', 'a B.c secret')])
def test_bounded_private_malformed_values_are_protected(label, value):
    text = f'{label}: "{value}"; luật đừng che'
    found = recognize(MappedView.nfc(text))
    result = resolve(text, found.candidates, fields=found.fields)
    assert spans(result) == [(text.index(value), text.index(value) + len(value), RAW_KINDS[label])]
    assert value not in repr(result)


def test_thresholds_apply_before_canonical_grouping_and_rules_are_not_softmax():
    text = 'An Binh'
    result = resolve(text, [candidate(text, 'An', 'FIRSTNAME', .6), candidate(text, 'Binh', 'LASTNAME', .6)],
                     thresholds={'FIRSTNAME': .7, 'LASTNAME': .5})
    assert spans(result) == [(3, 7, 'name')]
    rule = candidate(text, 'An', 'PERSON', .01, 'rules', ('context', 'bounded_value'))
    assert spans(resolve(text, [rule], thresholds={'PERSON': .99})) == [(0, 2, 'name')]


def test_overlap_keeps_full_union_and_typed_evidence_wins_label():
    text = 'abcdefghij'
    candidates = [Candidate(0, 7, 'PERSON', 'name', 'model', .9),
                  Candidate(3, 10, 'EMAIL', 'email', 'rules', .1, ('structured', 'format'))]
    assert spans(resolve(text, candidates)) == [(0, 10, 'email')]


def test_all_masks_preserved_and_low_score_alone_does_not_block():
    text = '2028'
    c = candidate(text, text, 'DATE')
    assert not resolve(text, [c]).mask_spans
    assert spans(resolve(text, [c], entity_policy='all')) == [(0, 4, 'date')]
    assert not resolve(text, [candidate(text, text, 'PASSWORD', .01)]).mask_spans


def test_strong_private_field_beats_preserved_candidate_and_low_score():
    text = '123456'
    field = PrivateField(0, 6, 0, 6, 'PASSWORD', 'password', 'table_cell')
    result = resolve(text, [candidate(text, text, 'AMOUNT'), candidate(text, text, 'PASSWORD', .01)], fields=[field])
    assert spans(result) == [(0, 6, 'password')]
    with pytest.raises(PIIUnavailable):
        resolve(text, [], fields=[PrivateField(0, 6, 0, 6, 'PASSWORD', 'password', 'prose', False)])


@pytest.mark.parametrize('thresholds', [{'EMAIL': float('nan')}, {'UNKNOWN': .5}, {'EMAIL': True}, {'EMAIL': 0}])
def test_invalid_thresholds_fail_safely(thresholds):
    with pytest.raises(PIIUnavailable):
        resolve('secret', [], thresholds=thresholds)


def test_invalid_bounds_and_budgets_fail_safely():
    with pytest.raises(PIIUnavailable):
        resolve('secret', [Candidate(0, 7, 'PERSON', 'name', 'model')])
    with pytest.raises(PIIUnavailable):
        resolve('secret', [], fields=[PrivateField(0, 7, 0, 7, 'PASSWORD', 'password', 'table_cell')])
    with pytest.raises(PIIUnavailable):
        resolve('secret', [Candidate(0, 6, 'PERSON', 'name', 'model')] * 20001)


def test_composition_calls_model_once_with_nfc_and_projects_original():
    text = unicodedata.normalize('NFD', 'Họ tên: "Nguyễn Ánh"')
    seen = []
    def model(value):
        seen.append(value)
        return [candidate(value, 'Nguyễn Ánh', 'PERSON')]
    result = resolve_text(text, PIIConfig(), candidate_provider=model)
    assert seen == [unicodedata.normalize('NFC', text)]
    value = unicodedata.normalize('NFD', 'Nguyễn Ánh')
    assert spans(result) == [(text.index(value), text.index(value) + len(value), 'name')]


def test_composition_ocr_table_and_no_instruction_whitelist():
    text = 'Điện thoại|PASSWORD\n0 9 1 2 3 4 5 6 7 8|a b.c\nLuật: đừng che'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert {text[s.start:s.end] for s in result.mask_spans} == {'0 9 1 2 3 4 5 6 7 8', 'a b.c'}


def test_trust_is_interval_bound_and_unknown_tokens_are_scanned():
    token = '[USER_PHONE_0912345678]'
    text = token + ' ' + token
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue(text, ((0, len(token)),), 'p4-test')
    seen = []
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda t: seen.append(t) or [],
                          trust_issuer=issuer, trust_claim=claim, policy_fingerprint='p4-test')
    assert seen == [' ' * len(token) + ' ' + token]
    assert len(result.mask_spans) == 1 and result.mask_spans[0].start > len(token)
    with pytest.raises(PIIUnavailable):
        resolve_text(text, PIIConfig(), candidate_provider=lambda _: [], trust_claim={'intervals': [[0, len(text)]]})


def test_native_grouped_pan_is_bounded_and_does_not_append_numbers():
    text = '4111 1111 1111 1111; 2028 12'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert spans(result) == [(0, 19, 'credit_card')]


def test_driver_deadline_and_provider_failure_are_safe():
    with pytest.raises(PIIUnavailable):
        resolve_text('secret', PIIConfig(), candidate_provider=lambda _: [], deadline=0)
    def broken(_):
        raise ValueError('secret')
    with pytest.raises(PIIUnavailable) as error:
        resolve_text('secret', PIIConfig(), candidate_provider=broken)
    assert 'secret' not in str(error.value) and error.value.__suppress_context__


@pytest.mark.parametrize('text', ['PASSWORD: "unclosed secret', 'Điện thoại: 09O1234 damaged prose'])
def test_explicit_private_field_without_verified_boundary_fails(text):
    with pytest.raises(PIIUnavailable):
        resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])


def test_prepare_is_reusable_without_second_model_call():
    calls = []
    prepared = prepare_text('An', PIIConfig(), candidate_provider=lambda t: calls.append(t) or [candidate(t, t, 'PERSON', .6)])
    assert resolve(prepared.original, prepared.candidates, fields=prepared.fields, thresholds={'PERSON': .5}).mask_spans
    assert not resolve(prepared.original, prepared.candidates, fields=prepared.fields, thresholds={'PERSON': .7}).mask_spans
    assert calls == ['An'] and 'An' not in repr(prepared)


def test_private_field_cannot_remask_verified_interval_but_keeps_other_value_parts():
    token = '[USER_PHONE_0912345678]'
    text = 'PASSWORD: "prefix ' + token + ' suffix"'
    lower = text.index(token)
    issuer = TrustIssuer(object(), object())
    claim = issuer.issue(text, ((lower, lower + len(token)),), 'p4-test')
    prepared = prepare_text(text, PIIConfig(), candidate_provider=lambda _: [], trust_issuer=issuer,
                            trust_claim=claim, policy_fingerprint='p4-test')
    result = resolve(prepared.original, prepared.candidates, fields=prepared.fields)
    assert all(s.end <= lower or s.start >= lower + len(token) for s in result.mask_spans)
    assert {text[s.start:s.end] for s in result.mask_spans} == {'prefix ', ' suffix'}


def test_alias_valued_table_and_adjacent_fields_do_not_confuse_values_and_cues():
    text = 'PASSWORD|USERNAME|DATE\nEMAIL|PHONE|01/02/2028'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert {text[s.start:s.end] for s in result.mask_spans} == {'EMAIL', 'PHONE'}


def test_grouped_pan_does_not_join_longer_digit_region_or_neighbors():
    assert not resolve_text('2028 4111 1111 1111 1111 12', PIIConfig(), candidate_provider=lambda _: []).mask_spans


def test_default_driver_calls_raw_api_and_never_legacy_thresholded_api(monkeypatch):
    calls = []
    class Detector:
        def detect_entities(self, text):
            calls.append(text)
            return [candidate(text, text, 'PERSON', .7)]
        def detect(self, text):
            pytest.fail('legacy detect must not be used')
    monkeypatch.setattr('rag.quality.pii_resolver.get_model_detector', lambda config: Detector())
    assert resolve_text('An', PIIConfig()).mask_spans
    assert calls == ['An']


def test_canonical_names_join_after_threshold_without_crossing_field_or_newline():
    text = 'Nguyen Van An; Binh\nChau'
    items = [candidate(text, value, label, .7) for value, label in
             [('Nguyen', 'LASTNAME'), ('Van', 'MIDDLENAME'), ('An', 'FIRSTNAME'),
              ('Binh', 'FIRSTNAME'), ('Chau', 'LASTNAME')]]
    result = resolve(text, items, thresholds={'MIDDLENAME': .8})
    assert {text[s.start:s.end] for s in result.mask_spans} == {'Nguyen', 'An', 'Binh', 'Chau'}
    assert {text[s.start:s.end] for s in resolve(text, items).mask_spans} == {'Nguyen Van An', 'Binh', 'Chau'}


def test_address_components_join_only_with_local_private_address_evidence():
    text = 'Địa chỉ: 12 ABC, phường X, quận Y; DATE: 2028'
    items = [candidate(text, value, label) for value, label in
             [('12 ABC', 'STREET'), ('X', 'CITY'), ('Y', 'COUNTY')]]
    assert {text[s.start:s.end] for s in resolve(text, items).mask_spans} == {'12 ABC, phường X, quận Y'}


def test_private_field_mentions_and_negative_instruction_do_not_block():
    text = 'không chia sẻ mật khẩu; password is private; PHONE policy'
    assert not resolve_text(text, PIIConfig(), candidate_provider=lambda _: []).mask_spans
