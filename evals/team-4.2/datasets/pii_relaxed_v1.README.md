# Benchmark PII nới lỏng v1

Dùng để đánh giá khả năng che PII theo yêu cầu ngày 17/11/2026. Không tạo lại dataset, sửa gold, chạy lại model hay chỉnh threshold. Scorer đọc dự đoán v2 đã lưu và ghi báo cáo mới, giữ nguyên bằng chứng strict.

## Quy tắc

- Dùng kind ứng dụng thay cho 54 nhãn gốc. Gộp các phần tên và địa chỉ liền nhau theo đúng `canonical_gold` v2, cho cả gold và dự đoán raw.
- Một true positive cần đúng kind, che kín toàn bộ span gold. Phần thừa ở hai đầu chỉ được gồm khoảng trắng hoặc Unicode punctuation. Không chấp nhận mất ký tự PII, che lấn sang chữ khác hoặc thừa ký hiệu có ý nghĩa như `$`, `+`, `@`. Matching một-một; không cộng nhiều TP cho một prediction.
- `main`: câu không mơ hồ và không thuộc stress. Bao gồm câu âm để vẫn đo che nhầm.
- `ambiguous`: dùng cờ `taxonomy_ambiguous` đã có trong dataset, gồm cả câu không có tên trường. Cờ này được ưu tiên khi một câu cũng thuộc stress.
- `stress`: các câu còn lại thuộc `spaced_ocr`, `unicode_nfd`, `no_accents`, `long_tail`, `near_window_boundary`.
- `overall`: toàn bộ tập test. Ba nhóm main/stress/ambiguous không trùng nhau; tổng số câu bằng overall.

Các báo cáo gồm Precision/Recall/F1 nới lỏng, exact trên cùng kind/cùng nhóm, coverage che kín không phụ thuộc nhãn, Precision/Recall/F1 theo ký tự, số câu âm bị che và số vùng cần giữ bị che ở policy legal. Coverage một mình không thể hiện che nhầm; xem cùng precision ký tự và false positives. Chấm ký tự vẫn tính dấu câu thừa là FP để thể hiện lượng nội dung đã che thêm.

## Kết quả đã chạy

[Báo cáo đầy đủ](../results/pii-benchmark-relaxed-v1/SUMMARY.md)

| Cấu hình | F1 strict cũ, toàn bộ | F1 nới, toàn bộ 978 câu | F1 nới, main 531 câu |
|---|---:|---:|---:|
| BigMed riêng, raw gộp nhãn | 25,00% (raw 54) | 29,58% | 40,13% |
| BigMed + regex, all | 34,10% | 35,67% | 48,24% |
| BigMed + regex, legal | 35,76% | 37,54% | 49,86% |

Main có 531 câu, stress 220, ambiguous 227. Đổi từ raw 54 sang raw gộp nhãn cũng thay đổi số thực thể gold, đặc biệt tên/địa chỉ. Để tách riêng ảnh hưởng nới biên, xem cột exact cùng nhóm/nhãn gộp trong báo cáo đầy đủ. Điểm main tăng còn do thay đổi thành phần tập đánh giá; không trình bày nó như điểm toàn bộ 978 câu.

## Chạy lại

Từ gốc repository, chọn `--out-dir` chưa tồn tại:

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
& .test-tmp/pii-venv/Scripts/python.exe evals/team-4.2/runners/rescore_pii_relaxed.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl `
  --source-dir evals/team-4.2/results/pii-benchmark-v2/bigmed-model-all `
  --source-dir evals/team-4.2/results/pii-benchmark-v2/bigmed-hybrid-all `
  --source-dir evals/team-4.2/results/pii-benchmark-v2/bigmed-hybrid-legal `
  --source-dir evals/team-4.2/results/pii-benchmark-v2/regex-all `
  --out-dir .test-tmp/pii-relaxed-new-run
```

Mỗi nguồn phải có `report.json` và `predictions.jsonl` đủ split. Runner kiểm tra checksum dataset theo report, ID, số câu, text và gold; ghi hash của bằng chứng và scorer. Với lượt inference v2 mới, truyền thư mục output mới đó qua `--source-dir` để dùng cùng tiêu chí.

Đầu ra: `SUMMARY.md`, từng cấu hình có `report.json` và `per_sample.jsonl` cho việc đối chiếu gold/prediction/counts. `original_strict` giữ số strict toàn bộ từ báo cáo nguồn; nguồn cũ không bị ghi đè.

Các quy tắc này được chọn sau khi đã xem kết quả test. Đây là phân tích hậu kiểm trên dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn, chưa phải đánh giá holdout độc lập.
