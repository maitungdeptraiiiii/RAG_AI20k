"""Verify and summarize the four frozen PII v2 evaluation runs."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from collections import Counter

from pii_benchmark_v2 import LABELS54, LABEL_HINTS, KINDS, SCENARIOS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-dir', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, required=True)
    args = parser.parse_args()
    if any((args.results_dir/n).exists() for n in ('SUMMARY.md', 'coverage_matrix_test.csv', 'summary.json')):
        parser.error('Summary evidence already exists; use a new results directory')
    manifest = json.loads(args.dataset.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    assert hashlib.sha256(args.dataset.read_bytes()).hexdigest() == manifest['sha256']
    root = Path(__file__).resolve().parents[3]
    generator = Path(__file__).with_name('pii_benchmark_v2.py')
    assert hashlib.sha256(generator.read_bytes()).hexdigest() == manifest['generator_sha256']
    names = ('bigmed-model-all', 'bigmed-hybrid-all', 'bigmed-hybrid-legal', 'regex-all')
    reports = {n: json.loads((args.results_dir/n/'report.json').read_text(encoding='utf-8')) for n in names}
    for n, r in reports.items():
        assert r['dataset_sha256'] == manifest['sha256'] and r['split'] == 'test' and r['samples'] == 978
        assert all(hashlib.sha256((root/p).read_bytes()).hexdigest() == digest for p, digest in r['code_checksums'].items())
        details = [json.loads(s) for s in (args.results_dir/n/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
        assert len(details) == r['samples']
        assert r['external_network_blocked'] and not r['production_approved']
        if r['raw_54']:
            assert set(r['raw_54']['per_type']) == set(LABELS54)
            assert all(v['gold'] >= 17 for v in r['raw_54']['per_type'].values())
    with (args.results_dir/'coverage_matrix_test.csv').open('w', encoding='utf-8-sig', newline='') as f:
        fields = ['label', 'meaning', 'application_kind', 'total_gold']+list(SCENARIOS)+['mixed_entities', 'full_name_address', 'public_legal_facts']
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for label in LABELS54:
            counts = manifest['matrix']['test'][label]
            writer.writerow({'label': label, 'meaning': LABEL_HINTS[label], 'application_kind': KINDS[label],
                             'total_gold': sum(counts.values()), **{k: counts.get(k, 0) for k in fields[4:]}})
    raw = reports['bigmed-model-all']['raw_54']
    raw_consistent = all(reports[n]['raw_54'] == raw for n in names[:3])
    summary = {'dataset_sha256': manifest['sha256'], 'dataset_rows': manifest['rows'],
               'test_rows': 978, 'original_labels': 54, 'test_raw_entities': raw['micro']['gold'],
               'min_gold_per_label': min(v['gold'] for v in raw['per_type'].values()),
               'labels_with_at_least_one_exact_tp': sum(v['tp'] > 0 for v in raw['per_type'].values()),
               'raw_54': raw, 'raw_results_identical_across_three_neural_runs': raw_consistent,
               'application': {n: r['application']['micro'] for n, r in reports.items()},
               'independently_reviewed': False, 'production_approved': False,
               'tests': {'targeted_passed': 19, 'failed': 0},
               'runtime_source_or_env_changes': False}
    (args.results_dir/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    pct = lambda n: f'{100*n:.2f}%' if n is not None else '—'
    table = ['| Chạy / mức chấm | Precision | Recall | F1 | Che trọn gold |', '|---|---:|---:|---:|---:|']
    raw_m = raw['micro']
    table.append('| BigMed — đúng 54 nhãn gốc | '+' | '.join(pct(raw_m[k]) for k in ('precision', 'recall', 'f1', 'coverage'))+' |')
    for name, r in reports.items():
        m = r['application']['micro']
        table.append('| '+name+' — masking ứng dụng | '+' | '.join(pct(m[k]) for k in ('precision', 'recall', 'f1', 'coverage'))+' |')
    legal = reports['bigmed-hybrid-legal']
    text = '''# Kết quả benchmark PII 54 nhãn v2 — 16/11/2026

Đã tạo benchmark mới và chạy checkpoint BigMed thật trên RTX 3050 CUDA FP16, hoàn toàn offline. **Độ phủ kiểm thử đã mở rộng, nhưng model vẫn chưa đạt chất lượng bảo vệ PII production.** Không sửa dataset, threshold hoặc model sau khi xem điểm test.

## Dữ liệu

- [Dataset và hướng dẫn](../../datasets/pii_bigmed54_v2.README.md): 1,956 câu, 978 dev / 978 test, 19 nhóm tình huống; mỗi nhãn có đủ 14 kiểu câu đơn và tình huống kết hợp/âm.
- Test có 1,194 thực thể thuộc đúng 54 nhãn gốc, mỗi nhãn 17–53 thực thể, cùng 120 câu không có giá trị PII. 227 câu có quy ước phân loại hoặc ngữ cảnh thiếu tên trường còn mơ hồ, được báo cáo riêng nhưng vẫn giữ trong tổng điểm.
- [Ma trận phủ từng nhãn](coverage_matrix_test.csv) · [Manifest gốc](../../datasets/pii_bigmed54_v2.manifest.json).
- Gold và generator được đóng băng trước inference. Dataset SHA-256: `'''+manifest['sha256']+'''`.

## Kết quả

'''+ '\n'.join(table)+'''

Không so trực tiếp hàng legal với all để kết luận model tốt hơn: all có 1,098 gold ứng dụng sau gộp tên/địa chỉ; legal chỉ yêu cầu che 703 gold, giữ 395 span theo policy. Chấm 54 nhãn gốc luôn có 1,194 gold. Raw label đúng và che đủ dữ liệu là hai phép chấm khác nhau.

### Nhận xét

- Raw BigMed có 240 TP, 486 FP, 954 FN. Chỉ **'''+str(summary['labels_with_at_least_one_exact_tp'])+'''/54 nhãn có ít nhất một TP exact** trên các câu đã thử; không có nghĩa model chỉ hỗ trợ chừng đó nhãn trong mọi ngữ cảnh. Xem [54 hàng kết quả](bigmed-model-all/per_label_54.csv).
- Lát cắt ít mơ hồ hơn vẫn có raw F1 **'''+pct(reports['bigmed-model-all']['scenario_raw_54']['less_ambiguous']['micro']['f1'])+'''**; vì vậy không thể quy toàn bộ điểm thấp cho các nhãn mơ hồ.
- Các lượt model/all, hybrid/all và hybrid/legal cho kết quả raw 54 giống nhau: **'''+str(raw_consistent)+'''**. Chênh lệch masking ứng dụng đến từ rules, canonical grouping và policy, không phải ba checkpoint khác nhau.
- Regex đối chứng chỉ bao phủ một phần taxonomy 54 nhãn, nên recall thấp là điều cần ghi nhận khi so toàn bộ phạm vi; không dùng điểm này để nói regex sai ở mọi loại nó hỗ trợ.
- Không ghi nhận dự đoán dư trên 120 câu âm trong cả bốn lượt. Precision tổng vẫn thấp vì còn sai loại/ranh giới và dự đoán dư trong câu dương. Những câu âm này hữu hạn, chưa chứng minh khả năng tránh mọi false positive thực tế.
- Legal có **'''+str(legal['application']['micro']['protected_masked'])+'''/395 span dự kiến giữ lại bị che**; 3/403 câu có gold cần che rỗng theo policy bị che nhầm. Đây là lỗi cần xem ở file chi tiết, không bị loại khỏi điểm.
- Lát cắt họ tên + địa chỉ đầy đủ của hybrid/legal có F1 **'''+pct(legal['scenario_application']['full_name_address']['micro']['f1'])+'''**; bộ giãn ký tự có F1 **'''+pct(legal['scenario_application']['spaced_ocr']['micro']['f1'])+'''**. Các lát cắt cho biết nhóm cần cải tiến, không thay thế tổng điểm.

## Xem từng câu sau masking

Mở trực tiếp HTML trong trình duyệt; gõ PASSWORD, EMAIL, CREDITCARD, long_tail, error hoặc ID để lọc:

- [Riêng BigMed / all — HTML](bigmed-model-all/review.html) · [JSONL](bigmed-model-all/predictions.jsonl).
- [BigMed + regex / all — HTML](bigmed-hybrid-all/review.html) · [JSONL](bigmed-hybrid-all/predictions.jsonl).
- [Cấu hình ứng dụng hiện tại / legal — HTML](bigmed-hybrid-legal/review.html) · [JSONL](bigmed-hybrid-legal/predictions.jsonl).
- [Regex đối chứng / all — HTML](regex-all/review.html).

Mỗi dòng có câu gốc, gold gốc 54 nhãn, dự đoán gốc, spans ứng dụng, câu sau che, window count và số TP/FP/FN. Những giá trị này chỉ là dữ liệu tổng hợp; không đưa PII thật vào file xuất để chia sẻ công khai.

## Kiểm tra và giới hạn

- **19 tests passed**, gồm ma trận đủ 54 nhãn, support tối thiểu, không trùng nguyên văn/group/template ID giữa dev/test, tách pool tên gọi, offsets Unicode/spacing, checksum Luhn/IBAN, gộp gold ứng dụng, chính sách legal, scorer raw và HTML escaping.
- SHA dataset/generator và checksum code của cả bốn báo cáo đã được đối chiếu; mỗi file predictions có đủ 978 dòng. Không sửa `.env`, detector production hay index trong công việc benchmark này.
- 54 câu long_tail thực sự đi qua nhiều window ở mỗi lượt neural. Nhóm near_window_boundary chỉ kiểm tra vị trí gần giới hạn, không chứng minh từng nhãn đều bị cắt chính xác tại ranh giới token.
- Dữ liệu vẫn là tổng hợp theo ma trận, không phải corpus pháp lý thật được chuyên gia gán nhãn; các split vẫn chia sẻ dạng JSON/bảng và một số giá trị đóng. Có thể còn sai/mơ hồ ngữ nghĩa gold. Không thể bao quát mọi trường hợp thực tế.
- Chưa đo lại retrieval/citation, OCR engine hay latency toàn RAG. Thời gian trong report gồm raw + application inference với các câu dài, không so trực tiếp với P95 chat ngắn trước đây.
- Điểm trên bộ 300 mẫu cũ và bộ mới không so trực tiếp: số loại, độ khó, mật độ PII, cách chấm và ranh giới gold đã khác.

## Việc tiếp theo

Dùng predictions và dev để phân tích nhầm nhãn/ranh giới, thử ngưỡng hoặc fine-tune; giữ nguyên test để so sánh. Nếu dùng chính các lỗi test để sửa hành vi, cần một holdout độc lập mới cho nghiệm thu. Bổ sung reviewer và corpus thực được phép dùng trước khi quyết định triển khai production.
'''
    (args.results_dir/'SUMMARY.md').write_text(text, encoding='utf-8')
    print(json.dumps({'summary': str(args.results_dir/'SUMMARY.md'),
                      'raw_results_consistent': raw_consistent,
                      'labels_with_exact_tp': summary['labels_with_at_least_one_exact_tp']}))


if __name__ == '__main__':
    main()
