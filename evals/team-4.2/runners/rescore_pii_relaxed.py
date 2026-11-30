"""Rescore frozen v2 predictions for practical masking without running a model."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import unicodedata

from pii_benchmark_v2 import KINDS, canonical_gold
from rag.quality.pii_eval import metrics, score_sample


STRESS = {'spaced_ocr', 'unicode_nfd', 'long_tail', 'near_window_boundary', 'no_accents'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_predictions(text, entities):
    row = {'text': text, 'entities': [dict(e, kind=KINDS[e['label']]) for e in entities]}
    return canonical_gold(row, 'all')


def boundary_noise(text):
    # Symbols (currency, +, @, etc.) are meaningful; only punctuation/space is tolerated.
    return all(c.isspace() or unicodedata.category(c).startswith('P') for c in text)


def relaxed_counts(text, gold, predicted, protected=()):
    gold, predicted = sorted(set(map(tuple, gold))), sorted(set(map(tuple, predicted)))
    candidates = []
    for a, b, kind in gold:
        candidates.append([i for i, (x, y, guessed) in enumerate(predicted)
                           if guessed == kind and x <= a and y >= b
                           and boundary_noise(text[x:a]) and boundary_noise(text[b:y])])
    # Maximum one-to-one matching: one broad prediction cannot earn several TPs.
    owner = {}

    def match(g, seen):
        for p in candidates[g]:
            if p in seen:
                continue
            seen.add(p)
            if p not in owner or match(owner[p], seen):
                owner[p] = g
                return True
        return False

    tp = sum(match(g, set()) for g in range(len(gold)))
    counts = score_sample(gold, predicted, protected)
    counts.update(tp=tp, fp=len(predicted)-tp, fn=len(gold)-tp)
    gold_chars = {i for a, b, _ in gold for i in range(a, b)}
    pred_chars = {i for a, b, _ in predicted for i in range(a, b)}
    counts.update(char_tp=len(gold_chars & pred_chars), char_fp=len(pred_chars-gold_chars),
                  char_fn=len(gold_chars-pred_chars), negative_rows=int(not gold),
                  negative_rows_masked=int(not gold and bool(predicted)), rows=1)
    return counts


def finish(counts):
    out = metrics(counts)
    chars = metrics({'tp': counts['char_tp'], 'fp': counts['char_fp'], 'fn': counts['char_fn']})
    out['character_masking'] = {k: chars[k] for k in ('tp', 'fp', 'fn', 'precision', 'recall', 'f1')}
    out['negative_row_false_positive_rate'] = (
        counts['negative_rows_masked']/counts['negative_rows'] if counts['negative_rows'] else None)
    return out


def rescore(source, dataset):
    source_report = source/'report.json'
    predictions_path = source/'predictions.jsonl'
    report = json.loads(source_report.read_text(encoding='utf-8'))
    if digest(dataset) != report['dataset_sha256']:
        raise ValueError('Dataset checksum differs from source report')
    rows = {r['id']: r for r in (json.loads(s) for s in dataset.read_text(encoding='utf-8').splitlines() if s.strip())
            if r['split'] == report['split']}
    details = [json.loads(s) for s in predictions_path.read_text(encoding='utf-8').splitlines() if s.strip()]
    if len(details) != len(rows) or len(details) != report['samples'] or {d['id'] for d in details} != set(rows):
        raise ValueError('Incomplete or duplicate saved predictions')
    streams = ['application'] if report['config']['backend'] == 'regex' else ['raw_canonical', 'application']
    totals = {stream: defaultdict(Counter) for stream in streams}
    strict = {stream: defaultdict(Counter) for stream in streams}
    audits = []
    for d in details:
        row = rows[d['id']]
        if d['input_text'] != row['text'] or d['gold_entities'] != row['entities']:
            raise ValueError('Saved text/gold differs from frozen dataset: '+d['id'])
        bucket = 'ambiguous' if row['taxonomy_ambiguous'] else 'stress' if row['scenario'] in STRESS else 'main'
        audit = {'id': row['id'], 'scenario': row['scenario'], 'bucket': bucket,
                 'status': d.get('status', 'ok'), 'scores': {}}
        for stream in streams:
            policy = report['config']['entity_policy'] if stream == 'application' else 'all'
            gold = canonical_gold(row, policy)
            pred = d['application_predictions'] if stream == 'application' else canonical_predictions(row['text'], d['model_entities'])
            protected = [(e['start'], e['end']) for e in row['entities'] if policy == 'legal' and not e['legal_mask']]
            counts = relaxed_counts(row['text'], gold, pred, protected)
            exact = score_sample(gold, pred, protected)
            for key in ('overall', bucket, 'scenario:'+row['scenario']):
                totals[stream][key].update(counts)
                strict[stream][key].update(exact)
            audit['scores'][stream] = {'gold': gold, 'predictions': pred, 'relaxed': counts, 'strict_canonical': exact}
        audits.append(audit)
    return {
        'scoring_version': 'relaxed-masking-v1',
        'post_hoc_rescore': True,
        'dataset_sha256': digest(dataset), 'split': report['split'], 'samples': len(details),
        'source_config': report['config'],
        'source_availability': report.get('availability', 1.),
        'source_safe_errors': report.get('safe_errors', 0),
        'provenance': {str(p): digest(p) for p in (source_report, predictions_path, Path(__file__),
                                                Path(__file__).with_name('pii_benchmark_v2.py'))},
        'rules': {
            'labels': 'Canonical application kinds; adjacent name/address components merged using original v2 rules.',
            'match': 'Same canonical kind, entire gold span contained; extra boundary characters only whitespace or Unicode punctuation; one-to-one matching.',
            'main': 'Non-ambiguous rows outside stress scenarios, including negative rows.',
            'stress_scenarios': sorted(STRESS),
            'ambiguous': 'Original taxonomy_ambiguous flag; takes precedence over stress bucket.',
            'coverage': 'Full gold coverage by union of predictions regardless of kind; may include overmasking.',
            'character_masking': 'Union of masked characters regardless of kind; extra punctuation also counts as character FP.',
        },
        'limitations': ['Synthetic data without independent review.',
                        'Scoring rules selected after seeing test results; exploratory, not an independent holdout.',
                        'Main/stress/ambiguous partition changes the evaluation population; compare like-for-like slices.'],
        'original_strict': {'raw_54': report['raw_54']['micro'] if report['raw_54'] else None,
                            'application': report['application']['micro']},
        'streams': {s: {k: {'relaxed': finish(v), 'strict_canonical': metrics(strict[s][k])}
                        for k, v in totals[s].items()} for s in streams},
    }, audits


def percentage(value):
    return '—' if value is None else f'{value*100:.2f}%'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--source-dir', type=Path, action='append', required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error('Use a new output directory; source evidence is never overwritten')
    if len({p.name for p in args.source_dir}) != len(args.source_dir):
        parser.error('Source directory names must be unique')
    results = [(p, *rescore(p, args.dataset)) for p in args.source_dir]
    args.out_dir.mkdir(parents=True)
    lines = ['# BigMed — benchmark nới lỏng v1', '',
             'Chấm lại dự đoán đã lưu; không chạy lại hoặc thay đổi model, threshold hay gold.', '',
             'Gộp nhãn tên/địa chỉ; chấp nhận biên thừa khoảng trắng/dấu câu nếu che kín giá trị. '
             'Che thiếu hoặc che lấn sang chữ khác vẫn sai. Ghép đúng loại, một-một.', '',
             'Điểm chính là main. Ambiguous dùng cờ mơ hồ gốc và được tách trước; '
             'stress gồm OCR giãn ký tự, Unicode NFD, bỏ dấu, long_tail, near_window_boundary còn lại. '
             'Ba nhóm không trùng nhau. Overall giữ toàn bộ mẫu.', '',
             '| Cấu hình / dự đoán | Nhóm | Câu | P nới | R nới | F1 nới | F1 exact cùng nhóm/nhãn gộp | Phủ kín | Precision ký tự | Câu âm bị che / tổng âm |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    availability_notes = []
    for source, report, audits in results:
        target = args.out_dir/source.name
        target.mkdir()
        (target/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        (target/'per_sample.jsonl').write_text(''.join(json.dumps(a, ensure_ascii=False)+'\n' for a in audits), encoding='utf-8')
        availability_notes.append(f"- {source.name}: availability {percentage(report['source_availability'])}; "
                                  f"{report['source_safe_errors']} safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.")
        for stream, slices in report['streams'].items():
            for bucket in ('main', 'stress', 'ambiguous', 'overall'):
                if bucket not in slices:
                    continue
                item = slices[bucket]
                m = item['relaxed']
                fields = [source.name+' / '+stream, bucket, str(m['rows']),
                          *[percentage(m[k]) for k in ('precision', 'recall', 'f1')],
                          percentage(item['strict_canonical']['f1']), percentage(m['coverage']),
                          percentage(m['character_masking']['precision']),
                          f"{m['negative_rows_masked']}/{m['negative_rows']}"]
                lines.append('| '+' | '.join(fields)+' |')
    lines += ['', *availability_notes, '', 'Exact trong bảng dùng cùng nhãn gộp và cùng nhóm để thấy riêng ảnh hưởng của nới biên. '
              'Điểm strict 54 nhãn gốc và strict ứng dụng toàn bộ vẫn lưu trong `original_strict` của từng report.json. '
              'Che nhầm ký tự và che các giá trị cần giữ ở legal được lưu riêng trong report.', '',
              'Đây là phân tích hậu kiểm trên test đã xem kết quả, dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn; '
              'không coi điểm mới là kết quả trên holdout độc lập hay điểm strict 54 nhãn.', '']
    (args.out_dir/'SUMMARY.md').write_text('\n'.join(lines), encoding='utf-8')
    print(str(args.out_dir/'SUMMARY.md'))


if __name__ == '__main__':
    main()
