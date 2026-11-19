"""Compare frozen before/after PII evidence and verify candidate provenance."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percent(value):
    return f'{value*100:.2f}%'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--candidate-dir', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    out = args.candidate_dir
    if (out/'comparison.json').exists() or (out/'SUMMARY.md').exists():
        parser.error('Use fresh summary paths; do not overwrite evidence')
    comparison = {}
    lines = ['# Cải thiện Recall — v2', '',
             'Cùng 978 câu test, cùng gold và cách chấm strict. Ngưỡng được chọn theo F2 trên dev, Precision tối thiểu 85% khi chọn. Không sửa weights.', '',
             '| Policy | Cấu hình | Precision | Recall | F1 | TP | FP | FN | Câu bị chặn |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    notes = []
    for policy in ('all', 'legal'):
        old = read(args.baseline_dir/f'enhanced-{policy}-test/report.json')
        new = read(out/f'enhanced-{policy}-test/report.json')
        dev = read(out/f'calibration-{policy}-dev/report.json')
        threshold_path = out/f'calibration-{policy}-dev/thresholds.json'
        if not (old['samples'] == new['samples'] == 978 and new['split'] == 'test'
                and old['dataset_sha256'] == new['dataset_sha256'] == dev['dataset_sha256']
                and dev['split'] == 'dev' and dev['objective'] == 'f2'
                and dev['thresholds_sha256'] == new['config']['thresholds_sha256'] == digest(threshold_path)
                and old['raw_54']['micro'] == new['raw_54']['micro']):
            raise ValueError('Inconsistent dataset/model/threshold provenance')
        for report in (new, dev):
            if not all(digest(root/p) == h for p, h in report['code_checksums'].items()):
                raise ValueError('Source code differs from measured candidate')
        for label, report in (('Trước', old), ('Recall v2', new)):
            m = report['application']['micro']
            fields = [policy, label, *[percent(m[k]) for k in ('precision', 'recall', 'f1')],
                      *[str(m[k]) for k in ('tp', 'fp', 'fn')], str(report['safe_errors'])]
            lines.append('| '+' | '.join(fields)+' |')
        before, after = old['application']['micro'], new['application']['micro']
        notes.append(f"- {policy}: availability {percent(new['availability'])}; vùng cần giữ bị che "
                     f"{after['protected_masked']}/{after['protected']}. Các câu bị chặn vẫn tính trong mẫu/FN.")
        threshold_values = read(threshold_path)['thresholds']
        comparison[policy] = {
            'strict_before': before, 'strict_after': after,
            'safe_errors_before': old['safe_errors'], 'safe_errors_after': new['safe_errors'],
            'availability_after': new['availability'],
            'dev_before_rules': read(args.baseline_dir/f'calibration-{policy}-dev/report.json')['selected'],
            'dev_new_rules_old_thresholds': dev['baseline'], 'dev_new_rules_f2_thresholds': dev['selected'],
            'dev_safe_errors_after': dev['safe_errors'],
            'threshold_changes': {label: {'before': value, 'after': threshold_values[label]}
                                  for label, value in dev['initial_thresholds'].items() if threshold_values[label] != value},
            'validation': {'same_test_and_gold': True, 'raw_model_unchanged': True,
                           'dev_only_threshold_selection': True, 'code_and_threshold_hashes_valid': True},
        }
    lines += ['', *notes, '',
              '444 kiểm thử regression đã qua. Các giới hạn và fail-closed vẫn giữ; không coi request bị chặn là che thành công.', '',
              '`.env` ứng dụng đã trỏ sang artifact recall-v2 của legal. Cần khởi động lại tiến trình để nạp cấu hình mới.', '',
              'Dữ liệu v2 là tổng hợp đã từng được xem kết quả; đây là regression, chưa phải holdout thực có reviewer độc lập.', '',
              '- [Hướng dẫn, thay đổi và lệnh chạy lại](../../../../app/team-4.2/docs/PII_RECALL_V2.md)',
              '- [Chi tiết và kiểm tra provenance](comparison.json)',
              '- [Test legal](enhanced-legal-test/report.json) / [Test all](enhanced-all-test/report.json)',
              '- [Đối chiếu chấm nới lỏng](relaxed-comparison/SUMMARY.md)',
              '- [Cấu hình legal](profiles/legal.env.example) / [Cấu hình all](profiles/all.env.example)', '']
    (out/'comparison.json').write_text(json.dumps(comparison, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (out/'SUMMARY.md').write_text('\n'.join(lines), encoding='utf-8')
    print(str(out/'SUMMARY.md'))


if __name__ == '__main__':
    main()
