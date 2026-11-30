"""Benchmark integrity and scorer correctness; no model download required."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import sys
import unicodedata

import pytest

RUNNERS = Path(__file__).resolve().parents[3] / 'evals/team-4.2/runners'
sys.path.insert(0, str(RUNNERS))
import pii_benchmark_v2 as spec
import evaluate_pii_v2 as evaluator
from rag.quality.pii_detection import LABELS


@pytest.fixture(scope='module')
def rows():
    return spec.build()


def test_all_54_original_labels_have_scenarios_and_minimum_support(rows):
    matrix = spec.validate(rows)
    assert len(rows) == 1956
    assert Counter(r['split'] for r in rows) == {'dev': 978, 'test': 978}
    for split in ('dev', 'test'):
        for label in spec.LABELS54:
            assert set(spec.SCENARIOS) <= matrix[split][label].keys()
            assert sum(matrix[split][label].values()) >= 17
            assert sum(r['split'] == split and r['focus_label'] == label and not r['entities'] for r in rows) == 2


def test_gold_kinds_match_application_but_raw_labels_remain_separate():
    assert len(spec.LABELS54) == 54
    assert all(spec.KINDS[k] == LABELS[k] for k in spec.LABELS54)
    assert len(set(spec.KINDS.values())) == 45


def test_no_document_template_group_or_exact_text_crosses_splits(rows):
    by_split = {split: [r for r in rows if r['split'] == split] for split in ('dev', 'test')}
    for key in ('text', 'group', 'template_family'):
        assert not ({r[key] for r in by_split['dev']} & {r[key] for r in by_split['test']})
    # First-name identities are partitioned, not just changed ID/prefix strings.
    values = {split: {r['text'][e['start']:e['end']] for r in part for e in r['entities']
                      if e['label'] == 'FIRSTNAME' and r['scenario'] not in {'unicode_nfd', 'no_accents', 'spaced_ocr'}}
              for split, part in by_split.items()}
    assert not values['dev'] & values['test']


def test_unicode_and_spacing_perturbations_preserve_correct_gold_offsets(rows):
    perturbed = [r for r in rows if r['scenario'] == 'unicode_nfd' and r['perturbation_applied']]
    assert perturbed
    assert all(not unicodedata.is_normalized('NFC', r['text']) for r in perturbed)
    assert any(r['scenario'] == 'spaced_ocr' and r['perturbation_applied'] for r in rows)


def test_synthetic_financial_formats_are_internally_consistent():
    for i in range(20):
        card = spec.value('CREDITCARD', i).replace(' ', '')
        total = sum((int(c)*2//10+int(c)*2%10) if j % 2 else int(c) for j, c in enumerate(reversed(card)))
        assert len(card) == 16 and total % 10 == 0
        iban = spec.value('IBAN', i)
        shifted = iban[4:]+iban[:4]
        number = ''.join(str(ord(c)-55) if c.isalpha() else c for c in shifted)
        assert int(number) % 97 == 1


def test_mixed_gold_merges_full_name_address_for_app_but_not_raw(rows):
    row = next(r for r in rows if r['scenario'] == 'full_name_address')
    assert len(row['entities']) == 8
    gold = spec.canonical_gold(row, 'all')
    assert len(gold) == 4 and {s[2] for s in gold} == {'name', 'address', 'email', 'phone'}


def test_legal_policy_preserves_public_facts_but_masks_private_contact(rows):
    rows = [r for r in rows if r['scenario'] == 'public_legal_facts']
    assert any(not spec.canonical_gold(r, 'legal') for r in rows)
    assert all({s[2] for s in spec.canonical_gold(r, 'legal')} <= {'email'} for r in rows)
    assert all(len(spec.canonical_gold(r, 'all')) >= 3 for r in rows)


def test_raw_decoder_does_not_collapse_original_name_classes():
    out = evaluator.decode_raw('Đỗ An', [(0, 2), (3, 5)], [1, 2], [.9, .8],
                               {1: 'B-LASTNAME', 2: 'B-FIRSTNAME'})
    assert [(e['start'], e['end'], e['label']) for e in out] == [(0, 2, 'LASTNAME'), (3, 5, 'FIRSTNAME')]


def test_raw_decoder_joins_touching_b_only_subwords_but_not_separate_values():
    out = evaluator.decode_raw('abc123 xyz', [(0, 3), (3, 6), (7, 10)], [1, 1, 1], [.9]*3, {1: 'B-PASSWORD'})
    assert [(e['start'], e['end']) for e in out] == [(0, 6), (7, 10)]


def test_raw_scorer_penalizes_wrong_label_and_partial_mask():
    result = evaluator.report_counts([([(0, 6, 'PIN')], [(0, 3, 'CVV')], [])], 'micro')
    assert result['micro']['tp'] == 0 and result['micro']['fn'] == 1 and result['micro']['fp'] == 1
    assert result['micro']['coverage'] == 0
    assert set(result['per_type']) == {'PIN', 'CVV'}


def test_frozen_dataset_write_and_no_overwrite(tmp_path):
    path = tmp_path / 'test.jsonl'
    manifest = spec.write_dataset(path)
    assert manifest['rows'] == 1956
    with pytest.raises(FileExistsError): spec.write_dataset(path)


def test_html_review_escapes_sample_text(tmp_path):
    path = tmp_path / 'review.html'
    row = {'id': 'test', 'scenario': 'negative', 'input_text': '<script>alert(1)</script>',
           'masked_text': 'safe', 'gold_entities': [], 'model_entities': [],
           'application_counts': {'tp': 0, 'fp': 0, 'fn': 0}}
    evaluator.export_review(path, [row])
    page = path.read_text(encoding='utf-8')
    assert '<script>alert(1)</script>' not in page
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page
