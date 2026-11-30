"""Realistic field syntax regression; independent values, no benchmark gold."""
import unicodedata
from dataclasses import replace
from pathlib import Path
import sys

import pytest

from rag.quality.pii_detection import PIIConfig, PIIUnavailable
from rag.quality.pii_resolver import prepare_text, resolve_text


@pytest.mark.parametrize('text,value,kind', [
    ('Mã BIC: DEUTDEFF.', 'DEUTDEFF', 'bic'),
    ('Số tài khoản ngân hàng:\r\n\t12345678901\nGhi chú khác.', '12345678901', 'bank'),
    ('Email: “hoa+hopdong@sample.org”', 'hoa+hopdong@sample.org', 'email'),
    ('Mật khẩu = «Sunset#8421»', 'Sunset#8421', 'password'),
    ('Tên tài khoản: thanh_toan_42. Vui lòng bảo mật.', 'thanh_toan_42', 'account_name'),
    ('Tên gọi: Tú Anh.', 'Tú Anh', 'name'),
    ('Họ: Trần.', 'Trần', 'name'),
    ('Tỉnh cư trú: Bình Định.', 'Bình Định', 'address'),
    ('Mã bưu chính: 55000.', '55000', 'address'),
    ('Mã PIN của tôi là 6392.', '6392', 'pin'),
    ('Thông tin email như sau: hoa@sample.org.', 'hoa@sample.org', 'email'),
])
def test_fields_mask_exact_value_without_following_prose(text, value, kind):
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert [(text[s.start:s.end], s.kind) for s in result.mask_spans] == [(value, kind)]


def test_decomposed_name_keeps_original_offsets():
    text = unicodedata.normalize('NFD', 'Họ: Nguyễn.')
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert [text[s.start:s.end] for s in result.mask_spans] == [unicodedata.normalize('NFD', 'Nguyễn')]


@pytest.mark.parametrize('text', [
    'Họ tên là thông tin cần bảo mật.',
    'Tỉnh cư trú cần được điền đầy đủ.',
    'Tên tài khoản được dùng khi đăng nhập.',
    'Password: read the documentation.',
    'Ngày sinh: 12/04/1992 was not supplied',
])
def test_mentions_and_unbounded_prose_are_not_values(text):
    if ':' in text:
        with pytest.raises(PIIUnavailable):
            prepare_text(text, PIIConfig(), candidate_provider=lambda _: [])
    else:
        # Mentions with no explicit unresolved field are permitted; ordinary
        # prose must never become a context-derived full-value mask.
        prepared = prepare_text(text, PIIConfig(), candidate_provider=lambda _: [])
        assert not prepared.fields


def test_quoted_password_punctuation_is_part_of_secret():
    text = 'PASSWORD: "Sunset#8421."'
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert [text[s.start:s.end] for s in result.mask_spans] == ['Sunset#8421.']


def test_evaluation_keeps_blocked_rows_instead_of_publishing_or_dropping(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'evals/team-4.2/runners'))
    import evaluate_pii_v2 as evaluator
    def blocked(_):
        raise PIIUnavailable()
    monkeypatch.setattr(evaluator, 'mask_text', blocked)
    config = PIIConfig()
    with pytest.raises(PIIUnavailable):
        evaluator.mask_for_evaluation('sensitive', config)
    enhanced = replace(config, backend='hybrid', model_dir='unused', enhancement='structured-v1',
                       thresholds_file='unused', thresholds_sha256='0'*64)
    assert evaluator.mask_for_evaluation('sensitive', enhanced) == (None, 'safe_error')
