"""Recall improvements retain scalar boundaries, precision floor and fail-closed limits."""
from copy import deepcopy
from pathlib import Path
import sys
import unicodedata

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'evals/team-4.2/runners'))
import calibrate_pii_thresholds as calibration
from rag.quality.pii_candidates import Candidate
from rag.quality.pii_detection import PIIConfig, PIIUnavailable
from rag.quality.pii_resolver import PreparedText, resolve_text


@pytest.mark.parametrize('text,value,kind', [
    ('Địa chỉ: 42 Nguyễn Trãi, Hà Nội; ghi chú khác', '42 Nguyễn Trãi, Hà Nội', 'address'),
    ('Tọa độ nhà: 10.1234, 106.5678.', '10.1234, 106.5678', 'gps_coordinates'),
    ('Căn hộ: căn hộ 203, tầng 8.', 'căn hộ 203, tầng 8', 'address'),
    ('Số đã che một phần: **** **** **** 4672.', '**** **** **** 4672', 'masked_number'),
    ('Email: h o a . a n h @ e x a m p l e . o r g.', 'h o a . a n h @ e x a m p l e . o r g', 'email'),
    ('Tên gọi của tôi là Hà Linh.', 'Hà Linh', 'name'),
    ('Tên tài khoản mà tôi khai báo là hoa_204.', 'hoa_204', 'account_name'),
    ('Số tài khoản ngân hàng ghi trên dòng dưới:\n12345678910', '12345678910', 'bank'),
    ('Dia chi: 42 Nguyen Trai, Ha Noi.', '42 Nguyen Trai, Ha Noi', 'address'),
    ('Toi la Tran Anh Thu, can tu van.', 'Tran Anh Thu', 'name'),
])
def test_context_restores_exact_values(text, value, kind):
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert [(text[s.start:s.end], s.kind) for s in result.mask_spans] == [(value, kind)]


def test_address_nfd_projection_and_neighbor_preservation():
    text = unicodedata.normalize('NFD', 'Địa chỉ: 36 Trần Phú, Đà Nẵng; Ngày hẹn: 12/03/2027')
    result = resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])
    assert [text[s.start:s.end] for s in result.mask_spans] == [unicodedata.normalize('NFD', '36 Trần Phú, Đà Nẵng')]


@pytest.mark.parametrize('text', [
    'Tôi là người cần hỗ trợ, không khai danh tính.',
    'Địa chỉ là thông tin cần bảo mật.',
    'Hãy điền email, địa chỉ, tọa độ nhà trước khi gửi.',
    'Số tiền: 1.234.567 đồng. Ngày hẹn: 12/03/2027.',
])
def test_mentions_and_public_legal_facts_are_not_private_values(text):
    assert not resolve_text(text, PIIConfig(), candidate_provider=lambda _: []).mask_spans


@pytest.mark.parametrize('text', [
    'Địa chỉ: please contact the office tomorrow',
    'Tọa độ nhà: 100.12, 200.34',
    'PASSWORD: "not closed',
    'Điện thoại: 09O1234 damaged prose',
])
def test_bad_or_unbounded_values_remain_blocked(text):
    with pytest.raises(PIIUnavailable):
        resolve_text(text, PIIConfig(), candidate_provider=lambda _: [])


def calibration_cohort():
    positive = {'text': 'An', 'entities': [{'start': 0, 'end': 2, 'label': 'FIRSTNAME', 'kind': 'name', 'legal_mask': True}]}
    rows = [deepcopy(positive) for _ in range(6)] + [{'text': 'An', 'entities': []}]
    prepared = [PreparedText('An', (Candidate(0, 2, 'FIRSTNAME', 'name', 'model', score),), ())
                for score in [.8]*2 + [.2]*5]
    return rows, prepared


def test_f2_accepts_recall_gain_with_precision_floor():
    rows, prepared = calibration_cohort()
    selected, report = calibration.select_thresholds(rows, prepared, objective='f2', min_precision=.85, min_support=2)
    assert selected['FIRSTNAME'] <= .2
    assert report['selected']['tp'] == 6 and report['selected']['fp'] == 1
    assert report['selected']['precision'] >= .85
    assert report['selected_f2'] > report['baseline_f2']
    assert report['grid'][0] == .05


def test_recall_tuning_respects_floor_and_protected_content():
    rows, prepared = calibration_cohort()
    selected, report = calibration.select_thresholds(rows, prepared, objective='f2', min_precision=.9, min_support=2)
    assert selected['FIRSTNAME'] == .5
    base = {'tp': 2, 'fp': 0, 'fn': 4, 'gold': 6, 'covered': 2, 'protected_masked': 0}
    more = {**base, 'tp': 6, 'fp': 1, 'fn': 0, 'covered': 6}
    assert calibration.feasible(more, base, objective='f2', min_precision=.85)
    assert not calibration.feasible({**more, 'protected_masked': 1}, base, objective='f2', min_precision=.85)


def test_initial_thresholds_and_blocked_rows_are_retained():
    rows, prepared = calibration_cohort()
    initial = {label: .75 for label in calibration.RAW_LABELS54}
    selected, report = calibration.select_thresholds(rows, [None]*len(rows), objective='f2', initial_thresholds=initial)
    assert selected == initial
    assert report['safe_errors'] == len(rows) and report['selected']['fn'] == 6
    with pytest.raises(ValueError):
        calibration.select_thresholds(rows, prepared, objective='f2', min_precision=float('nan'))
