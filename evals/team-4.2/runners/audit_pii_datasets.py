"""Audit existing PII gold data without changing labels or running a model."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from rag.quality.pii_eval import load_dataset


def skeleton(row):
    text = row['text']
    for entity in sorted(row['entities'], key=lambda e: e['start'], reverse=True):
        text = text[:entity['start']] + '<' + entity['kind'] + '>' + text[entity['end']:]
    # Article numbers alone do not create an independent negative template.
    return re.sub(r'\d+', '#', re.sub(r'\s+', ' ', text)).strip()


def values(rows):
    found = defaultdict(set)
    for row in rows:
        for entity in row['entities']:
            found[entity['kind']].add(row['text'][entity['start']:entity['end']])
    return found


def audit(path):
    rows = load_dataset(path)  # IDs, splits/groups, bounds/types and protected spans
    spans = Counter(e['kind'] for row in rows for e in row['entities'])
    partitions = {split: [r for r in rows if r['split'] == split] for split in ('dev', 'test')}
    templates = {split: Counter(skeleton(r) for r in part) for split, part in partitions.items()}
    entities_by_split = {split: values(part) for split, part in partitions.items()}
    cross_split = {}
    for kind in sorted(spans):
        dev = entities_by_split['dev'].get(kind, set())
        test = entities_by_split['test'].get(kind, set())
        cross_split[kind] = {'unique_dev': len(dev), 'unique_test': len(test),
                             'shared_unique_values': len(dev & test)}
    nearest = []
    for test in templates['test']:
        if templates['dev']:
            dev, ratio = max(((dev, SequenceMatcher(None, test, dev).ratio())
                              for dev in templates['dev']), key=lambda item: item[1])
            nearest.append({'test_skeleton': test, 'nearest_dev_skeleton': dev, 'similarity': ratio,
                            'test_rows': templates['test'][test]})
    overlapping = []
    whitespace = []
    for row in rows:
        ordered = sorted(row['entities'], key=lambda e: (e['start'], e['end']))
        if any(a['end'] > b['start'] for a, b in zip(ordered, ordered[1:])):
            overlapping.append(row['id'])
        if any(row['text'][e['start']:e['end']] != row['text'][e['start']:e['end']].strip()
               for e in ordered):
            whitespace.append(row['id'])
    source_labels = Counter(r.get('source_label') for r in rows if r.get('source_label'))
    result = {
        'file': path.as_posix(), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'schema_and_offset_validation': 'passed', 'rows': len(rows),
        'split_rows': {k: len(v) for k, v in partitions.items()},
        'positive_rows': sum(bool(r['entities']) for r in rows),
        'negative_rows': sum(not r['entities'] for r in rows),
        'reviewed_rows': sum(r.get('reviewed') is True for r in rows),
        'entities': sum(spans.values()), 'per_kind': dict(sorted(spans.items())),
        'distinct_texts': len({r['text'] for r in rows}),
        'exact_duplicate_rows': len(rows)-len({r['text'] for r in rows}),
        'exact_cross_split_texts': len({r['text'] for r in partitions['dev']} & {r['text'] for r in partitions['test']}),
        'unique_skeletons': {k: len(v) for k, v in templates.items()},
        'skeleton_rows': {k: [{'text': text, 'rows': count} for text, count in v.items()]
                          for k, v in templates.items()},
        'nearest_dev_skeletons': nearest,
        'entity_value_overlap': cross_split,
        'entity_unique_values': {k: len(v) for k, v in values(rows).items()},
        'overlapping_entity_rows': overlapping, 'entity_edge_whitespace_rows': whitespace,
        'unicode_replacement_rows': [r['id'] for r in rows if '\ufffd' in r['text']],
        'non_nfc_rows': [r['id'] for r in rows if not unicodedata.is_normalized('NFC', r['text'])],
        'source_label_counts': dict(sorted(source_labels.items())),
        'semantic_gold_review': 'not independently reviewed; structure checks do not establish semantic correctness',
    }
    return result, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('Use a new report path')
    dataset_dir = Path(__file__).resolve().parents[1] / 'datasets'
    paths = [dataset_dir / name for name in ('pii_synthetic_v1.jsonl', 'pii_challenge_v1.jsonl',
                                           'pii_bigmed54_smoke_v1.jsonl')]
    report, raw = [], []
    for path in paths:
        summary, rows = audit(path)
        report.append(summary)
        raw.append(rows)
    overlap = []
    for i in range(len(raw)):
        for j in range(i+1, len(raw)):
            a, b = values(raw[i]), values(raw[j])
            overlap.append({'datasets': [paths[i].name, paths[j].name],
                            'exact_shared_texts': len({r['text'] for r in raw[i]} & {r['text'] for r in raw[j]}),
                            'shared_entity_values': {k: len(a[k] & b[k]) for k in sorted(a.keys() & b.keys())}})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'datasets': report, 'cross_dataset_overlap': overlap},
                                   ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'report': str(args.out), 'datasets': [
        {k: r[k] for k in ('file', 'rows', 'entities', 'reviewed_rows', 'unique_skeletons', 'exact_duplicate_rows')}
        for r in report]}, ensure_ascii=True))


if __name__ == '__main__':
    main()
