import unicodedata

import pytest

from rag.quality.pii_detection import PIIUnavailable
from rag.quality.pii_views import MappedView
from rag.quality.pii_recognizers import recognize, find_fields


def detected(text):
    return recognize(MappedView.nfc(text))


def values(text, label):
    return [text[c.start:c.end] for c in detected(text).candidates if c.raw_label == label]


@pytest.mark.parametrize('text,label,value', [
    ('mail a+b@example.test.', 'EMAIL', 'a+b@example.test'),
    ('call +84 912 345 678', 'PHONE', '+84 912 345 678'),
    ('[USER_PHONE_0912345678]', 'PHONE', '0912345678'),
    ('CCCD: 001099123456', 'CCCD', '001099123456'),
    ('CMND: 123456789', 'CMND', '123456789'),
    ('MST: 1234567890-123', 'MST', '1234567890-123'),
    ('STK: 123456789012', 'BANKACCOUNT', '123456789012'),
    ('Hộ chiếu: B1234567', 'PASSPORT', 'B1234567'),
    ('Mã BHXH: 1234567890', 'INSURANCE_ID', '1234567890'),
    ('https://example.test/a?b=c', 'URL', 'https://example.test/a?b=c'),
    ('192.168.1.20', 'IPADDRESS', '192.168.1.20'),
    ('aa:bb:cc:dd:ee:ff', 'MACADDRESS', 'aa:bb:cc:dd:ee:ff'),
    ('4111111111111111', 'CREDITCARD', '4111111111111111'),
    ('GB82WEST12345698765432', 'IBAN', 'GB82WEST12345698765432'),
    ('BIC: DEUTDEFF', 'BIC', 'DEUTDEFF'),
    ('IMEI: 490154203237518', 'IMEI', '490154203237518'),
    ('VIN: 1HGCM82633A004352', 'VIN', '1HGCM82633A004352'),
    ('VRM: 30A-123.45', 'VRM', '30A-123.45'),
])
def test_formats(text, label, value):
    assert value in values(text, label)


def test_bounded_compaction():
    text = 'Điện thoại: "0 9 1 2 3 4 5 6 7 8"; Email: "a + b @ example . test"'
    result = detected(text)
    assert result.compact_views_used == 2
    assert values(text, 'PHONE') == ['0 9 1 2 3 4 5 6 7 8']
    assert values(text, 'EMAIL') == ['a + b @ example . test']
    assert '0912345678' not in repr(result)


@pytest.mark.parametrize('label,value', [('CREDITCARD', '4111111111111112'),
                                         ('IBAN', 'GB83WEST12345698765432'),
                                         ('IMEI', '490154203237519')])
def test_checksum_failure_private_context(label, value):
    result = detected(f'{label}: "{value}"')
    c = next(c for c in result.candidates if c.raw_label == label)
    assert 'context' in c.evidence
    assert 'checksum' not in c.evidence


def test_public_and_invalid_structured_values():
    text = '01.07.2026 84.000.000.000 đồng 1234567890123456 999.999.999.999 a..b@example.test'
    assert not detected(text).candidates


def test_field_mentions_and_prose_do_not_establish_boundaries():
    for text in ['phone email password', 'phone: please contact the office tomorrow',
                 'password: read the documentation', 'CCCD: not supplied']:
        assert not find_fields(MappedView.nfc(text))


def test_table_and_multiple_fields_do_not_cross_cells():
    text = 'phone\temail\n0 9 1 2 3 4 5 6 7 8\ta+b@example.test\nphone: "0912"; bank: "345678"'
    result = detected(text)
    assert all('\t' not in text[c.start:c.end] and ';' not in text[c.start:c.end] for c in result.candidates)
    assert '0 9 1 2 3 4 5 6 7 8' in values(text, 'PHONE')
    assert '0912345678' not in values(text, 'PHONE')


def test_json_quotes_and_escaped_content():
    text = '{"password": "a\\\"b", "phone":"0912345678"}'
    assert 'a\\\"b' in values(text, 'PASSWORD')
    assert values(text, 'PHONE') == ['0912345678']


def test_original_nfd_coordinates():
    text = unicodedata.normalize('NFD', 'Nguyễn: email a+b@example.test; Họ tên: "Đặng An"')
    assert values(text, 'PERSON') == [unicodedata.normalize('NFD', 'Đặng An')]
    assert values(text, 'EMAIL') == ['a+b@example.test']


def test_budgets_fail_closed():
    with pytest.raises(PIIUnavailable):
        detected(';'.join('phone: "0 9 1 2 3 4 5 6 7 8"' for _ in range(5)))
    with pytest.raises(PIIUnavailable):
        detected(';'.join('password: "x"' for _ in range(129)))
    with pytest.raises(PIIUnavailable):
        detected('password: "' + 'x' * 1025 + '"')


def test_hostile_text_and_policy_handoff():
    assert not detected('a' * 100000 + '@' + '.' * 1000).candidates
    assert values('DATE: "01/07/2026"; ORGANIZATION: "Example"', 'DATE') == ['01/07/2026']


def test_boundary_and_invalid_evidence_handoff():
    result = detected('CREDITCARD: "4111111111111112"; DATE: "31/02/2026"; PHONE: "unknown"')
    assert all(f.trustworthy_boundary and f.boundary_evidence == 'quoted_scalar' for f in result.fields)
    assert 'checksum_invalid' in next(c for c in result.candidates if c.raw_label == 'CREDITCARD').evidence
    assert 'calendar_invalid' in next(c for c in result.candidates if c.raw_label == 'DATE').evidence
    assert 'format_invalid' in next(c for c in result.candidates if c.raw_label == 'PHONE').evidence


@pytest.mark.parametrize('text,label', [('IP: 2001:db8::1', 'IPADDRESS'),
    ('MAC: 01:23:45:67:89:ab', 'MACADDRESS'), ('https://example.test/path', 'URL'),
    ('0x' + 'a' * 40, 'ETHEREUMADDRESS'),
    ('BITCOINADDRESS: 1BoatSLRHtKNngkdXEeobR76b53LETtpyT', 'BITCOINADDRESS'),
    ('Họ và tên: Nguyễn Văn An', 'PERSON')])
def test_additional_supported_formats(text, label):
    assert values(text, label)


def test_alias_spacing_and_field_bounds():
    assert values('số   điện thoại: "0912345678"', 'PHONE')
    view = MappedView.nfc('điện thoại: "0912345678"')
    f = find_fields(view)[0]
    assert view.source_text[f.start:f.end] == view.text[f.view_start:f.view_end] == '0912345678'


def test_too_long_url_fails_closed():
    with pytest.raises(PIIUnavailable):
        detected('https://example.test/' + 'a' * 1200)


@pytest.mark.parametrize('text', ['https://???', 'https://-example.test', 'a@example-.test', 'a@b..test'])
def test_invalid_host_formats(text):
    assert not detected(text).candidates


@pytest.mark.parametrize('label', ['PASSWORD', 'USERNAME'])
def test_quoted_secret_content_is_exact(label):
    text = f'{label}: " Case "'
    result = detected(text)
    field = next(f for f in result.fields if f.raw_label == label)
    assert text[field.start:field.end] == ' Case '
    assert values(text, label) == [' Case ']


@pytest.mark.parametrize('cue,value', [('Ngày sinh', '12/03/1990'),
    ('sinh ngày', '1990-03-12'), ('date of birth', '12-03-1990'),
    ('dateofbirth', '31/02/1990')])
def test_unquoted_birthday_legacy_formats(cue, value):
    assert values(f'{cue}: {value}', 'BIRTHDATE' if cue != 'dateofbirth' else 'DATEOFBIRTH') == [value]
    assert not find_fields(MappedView.nfc(f'{cue}: {value} was the filing date'))


@pytest.mark.parametrize('cue,value', [('Hộ chiếu', 'B12345678'),
    ('passport number', 'B1234567'), ('hộ chiếu số', 'B12345678')])
def test_unquoted_passport_legacy_formats(cue, value):
    assert values(f'{cue}: {value}', 'PASSPORT') == [value]
    assert not find_fields(MappedView.nfc(f'{cue}: {value} was not supplied'))


def test_markdown_separator_is_not_private_value():
    text = '| PASSWORD | EMAIL |\n| :--- | ---: |\n| Case | a+b@example.test |'
    result = detected(text)
    assert values(text, 'PASSWORD') == ['Case']
    assert all('---' not in text[f.start:f.end] for f in result.fields)


@pytest.mark.parametrize('value', ['+84 91 234 567', '+84 912 345 6789'])
def test_international_phone_wrong_grouped_length(value):
    assert not values(value, 'PHONE')
    result = detected(f'PHONE: "{value}"')
    candidate = next(c for c in result.candidates if c.raw_label == 'PHONE')
    assert 'format_invalid' in candidate.evidence
    assert 'format' not in candidate.evidence
    assert 'structured' not in candidate.evidence


@pytest.mark.parametrize('value', ['+84 91 234 5678', '+84 912 345 678', '+84 912-345-678'])
def test_international_phone_valid_grouped_length(value):
    assert values(value, 'PHONE') == [value]
    candidate = next(c for c in detected(f'PHONE: "{value}"').candidates if c.raw_label == 'PHONE')
    assert 'format' in candidate.evidence
    assert 'format_invalid' not in candidate.evidence


def test_litecoin_base58_check_evidence():
    import hashlib
    payload = b'\x30' + bytes(range(20))
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    number = int.from_bytes(payload + checksum, 'big')
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    address = ''
    while number:
        number, remainder = divmod(number, 58)
        address = alphabet[remainder] + address
    valid = detected(f'LITECOINADDRESS: "{address}"').candidates[0]
    assert valid.raw_label == 'LITECOINADDRESS' and 'checksum' in valid.evidence
    wrong = address[:-1] + ('1' if address[-1] != '1' else '2')
    invalid = detected(f'LITECOINADDRESS: "{wrong}"').candidates[0]
    assert invalid.raw_label == 'LITECOINADDRESS'
    assert 'checksum_invalid' in invalid.evidence and 'checksum' not in invalid.evidence


@pytest.mark.parametrize('text', ['PASSWORD\tEMAIL\nphone\ta@example.test',
    '| PASSWORD | EMAIL |\n| --- | --- |\n| phone | a@example.test |'])
def test_alias_data_cell_does_not_replace_header(text):
    assert values(text, 'PASSWORD') == ['phone']
    assert values(text, 'EMAIL') == ['a@example.test']


@pytest.mark.parametrize('cue', ['phone', 'email', 'password'])
def test_repeated_nonvalue_cues_have_bounded_format_work(monkeypatch, cue):
    import rag.quality.pii_recognizers as recognizers
    original = recognizers._format
    inspected = 0
    def bounded_format(label, value):
        nonlocal inspected
        inspected += len(value)
        assert len(value) <= 1024
        return original(label, value)
    monkeypatch.setattr(recognizers, '_format', bounded_format)
    text = (cue + ' ') * 8000
    assert not find_fields(MappedView.nfc(text))
    assert inspected <= len(text) * 350


def test_oversized_unquoted_private_value_fails_closed():
    with pytest.raises(PIIUnavailable):
        detected('PHONE: 0' + ' ' * 1024 + '912345678')
