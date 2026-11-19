"""Relaxed scoring accepts harmless padding, never incomplete or broad masking."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'evals/team-4.2/runners'))
import rescore_pii_relaxed as scorer


def test_full_coverage_with_punctuation_padding_but_not_missing_characters():
    text = 'Email: "an@example.test".'
    a, b = text.index('an@'), text.index('"', text.index('an@'))
    gold = [(a, b, 'email')]
    accepted = scorer.relaxed_counts(text, gold, [(a-1, b+2, 'email')])
    assert accepted['tp'] == 1 and accepted['fn'] == 0
    assert accepted['char_fp'] == 3
    for pred in ([(a, b-1, 'email')], [(0, len(text), 'email')], [(a, b, 'name')]):
        rejected = scorer.relaxed_counts(text, gold, pred)
        assert rejected['tp'] == 0 and rejected['fp'] == rejected['fn'] == 1


def test_symbols_are_not_ignorable_padding():
    counts = scorer.relaxed_counts('$123', [(1, 4, 'amount')], [(0, 4, 'amount')])
    assert counts['tp'] == 0


def test_name_components_merge_and_distinct_entities_do_not():
    spans = scorer.canonical_predictions('Đỗ An; Lê', [
        {'start': 0, 'end': 2, 'label': 'LASTNAME'},
        {'start': 3, 'end': 5, 'label': 'FIRSTNAME'},
        {'start': 7, 'end': 9, 'label': 'LASTNAME'},
    ])
    assert spans == [(0, 5, 'name'), (7, 9, 'name')]


def test_one_prediction_cannot_match_two_gold_entities():
    counts = scorer.relaxed_counts('a b', [(0, 1, 'name'), (2, 3, 'name')], [(0, 3, 'name')])
    assert counts['tp'] == 0 and counts['fn'] == 2
    counts = scorer.relaxed_counts('..', [(0, 1, 'name'), (1, 2, 'name')], [(0, 2, 'name')])
    assert counts['tp'] == 1 and counts['fn'] == 1


def test_negative_and_protected_overmasking_are_visible():
    counts = scorer.relaxed_counts('abc', [], [(0, 3, 'name')], [(0, 3)])
    result = scorer.finish(counts)
    assert result['fp'] == result['protected_masked'] == 1
    assert result['negative_row_false_positive_rate'] == 1
    assert result['character_masking']['precision'] == 0


def test_saved_run_partition_and_original_scores_are_preserved(tmp_path):
    base = ROOT/'evals/team-4.2'
    dataset = base/'datasets/pii_bigmed54_v2.jsonl'
    source = base/'results/pii-benchmark-v2/bigmed-model-all'
    report, audits = scorer.rescore(source, dataset)
    original = json.loads((source/'report.json').read_text(encoding='utf-8'))
    assert report['original_strict']['raw_54'] == original['raw_54']['micro']
    assert report['samples'] == len(audits) == 978
    # Rebuilding the original app score from saved predictions must agree exactly.
    rebuilt = report['streams']['application']['overall']['strict_canonical']
    assert rebuilt == original['application']['micro']
    for slices in report['streams'].values():
        assert sum(slices[b]['relaxed']['rows'] for b in ('main', 'stress', 'ambiguous')) == 978
        assert slices['overall']['relaxed']['tp'] >= slices['overall']['strict_canonical']['tp']
    rows = {r['id']: r for r in map(json.loads, dataset.read_text(encoding='utf-8').splitlines())}
    assert all(not rows[a['id']]['taxonomy_ambiguous'] for a in audits if a['bucket'] == 'main')
    # Corrupted/partial evidence must not silently become a better benchmark.
    broken = tmp_path/'broken'
    broken.mkdir()
    (broken/'report.json').write_bytes((source/'report.json').read_bytes())
    (broken/'predictions.jsonl').write_text('{}\n', encoding='utf-8')
    with pytest.raises(ValueError, match='Incomplete'):
        scorer.rescore(broken, dataset)
