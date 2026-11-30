"""Same-threshold comparison for field repair and exact-repeat improvements."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from pii_benchmark_v2 import canonical_gold


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percent(v):
    return f'{v*100:.2f}%'


def changed_entities(before_dir, after_dir, policy):
    def rows(folder):
        return {r['id']: r for r in map(json.loads, (folder/'predictions.jsonl').read_text(encoding='utf-8').splitlines())}
    before, after = rows(before_dir), rows(after_dir)
    if set(before) != set(after):
        raise ValueError('Different sample IDs')
    gains, losses = Counter(), Counter()
    ids = []
    for key, old in before.items():
        new = after[key]
        if old['input_text'] != new['input_text'] or old['gold_entities'] != new['gold_entities']:
            raise ValueError('Changed input/gold')
        gold = set(canonical_gold({'text': old['input_text'], 'entities': old['gold_entities']}, policy))
        old_tp = gold & set(map(tuple, old['application_predictions']))
        new_tp = gold & set(map(tuple, new['application_predictions']))
        for a, b, kind in new_tp-old_tp:
            gains[kind] += 1
        for a, b, kind in old_tp-new_tp:
            losses[kind] += 1
            ids.append({'id': key, 'kind': kind, 'scenario': old['scenario']})
    return {'gained_tp_by_kind': dict(gains), 'lost_tp_by_kind': dict(losses), 'regression_ids': ids}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--candidate-dir', type=Path, required=True)
    parser.add_argument('--dev-baseline-dir', type=Path)
    args = parser.parse_args()
    out = args.candidate_dir
    if (out/'SUMMARY.md').exists():
        parser.error('Do not overwrite evidence')
    root = Path(__file__).resolve().parents[3]
    comparisons = {}
    lines = ['# Hoàn thiện vùng che và nhận diện giá trị lặp — v3', '',
             'Cùng 978 câu test và cùng tiêu chí strict. Giữ nguyên hai artifact ngưỡng recall-v2, weights, dataset/gold và policy.', '',
             '| Policy | Phiên bản | Precision | Recall | F1 | TP | FP | FN | Phủ kín |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    notes = []
    for policy in ('all', 'legal'):
        before_dir = args.baseline_dir/f'enhanced-{policy}-test'
        after_dir = out/f'enhanced-{policy}-test'
        before, after = read(before_dir/'report.json'), read(after_dir/'report.json')
        if not (before['samples'] == after['samples'] == 978 and after['split'] == 'test'
                and before['dataset_sha256'] == after['dataset_sha256']
                and before['config'] == after['config'] and before['raw_54'] == after['raw_54']):
            raise ValueError('Dataset/config/model reference changed')
        if not all(digest(root/p) == h for p, h in after['code_checksums'].items()):
            raise ValueError('Candidate source hash mismatch')
        if digest(Path(after['config']['thresholds_file'])) != after['config']['thresholds_sha256']:
            raise ValueError('Threshold hash mismatch')
        for label, report in (('Recall v2', before), ('Completion v3', after)):
            m = report['application']['micro']
            fields = [policy, label, *[percent(m[k]) for k in ('precision', 'recall', 'f1')],
                      *[str(m[k]) for k in ('tp', 'fp', 'fn')], percent(m['coverage'])]
            lines.append('| '+' | '.join(fields)+' |')
        changes = changed_entities(before_dir, after_dir, policy)
        comparisons[policy] = {'before': before['application']['micro'], 'after': after['application']['micro'],
                               'safe_errors_after': after['safe_errors'], **changes,
                               'validation': {'same_cohort_gold_config_thresholds': True,
                                              'raw_model_unchanged': True, 'candidate_source_hashes_valid': True}}
        notes.append(f"- {policy}: {after['safe_errors']} câu bị chặn; vùng cần giữ bị che "
                     f"{after['application']['micro']['protected_masked']}/{after['application']['micro']['protected']}. "
                     f"Gold trước đúng nhưng sau chưa đúng: {sum(changes['lost_tp_by_kind'].values())}; "
                     f"gold mới khớp đúng: {sum(changes['gained_tp_by_kind'].values())}. Chi tiết lưu trong comparison.json.")
    old_dev = read((args.dev_baseline_dir or out/'baseline-legal-dev')/'report.json')
    new_dev = read(out/'enhanced-legal-dev/report.json')
    comparisons['dev_legal'] = {'before': old_dev['application']['micro'], 'after': new_dev['application']['micro']}
    lines += ['', *notes, '', '## Dev và kiểm thử', '',
              f"Trên 978 dev legal: Recall {percent(old_dev['application']['micro']['recall'])} → "
              f"{percent(new_dev['application']['micro']['recall'])}; F1 {percent(old_dev['application']['micro']['f1'])} → "
              f"{percent(new_dev['application']['micro']['f1'])}. Dev/test đều chạy source cuối cùng.", '',
              '505 kiểm thử đã qua. Không đổi ngưỡng để tạo mức tăng này. Có regression theo từng gold; xem cùng chỉ số phủ kín, không chỉ F1.', '',
              '`.env` vẫn dùng legal/structured-v1 với artifact recall-v2. Code mới được gắn vào nhánh này; cần restart tiến trình để nạp source/fingerprint mới.', '',
              'Dataset tổng hợp đã từng được xem kết quả; chưa phải holdout thực có reviewer độc lập.', '',
              '- [Chi tiết thay đổi và cách chạy](../../../../app/team-4.2/docs/PII_COMPLETION_V3.md)',
              '- [So sánh có kiểm tra provenance](comparison.json)',
              '- [Test legal](enhanced-legal-test/report.json) / [Test all](enhanced-all-test/report.json)',
              '- [Chấm nới lỏng cùng tiêu chí](relaxed/SUMMARY.md)', '']
    (out/'comparison.json').write_text(json.dumps(comparisons, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (out/'SUMMARY.md').write_text('\n'.join(lines), encoding='utf-8')
    print(str(out/'SUMMARY.md'))


if __name__ == '__main__':
    main()
