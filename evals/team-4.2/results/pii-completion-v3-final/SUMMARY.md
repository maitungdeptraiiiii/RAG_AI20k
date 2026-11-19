# Hoàn thiện vùng che và nhận diện giá trị lặp — v3

Cùng 978 câu test và cùng tiêu chí strict. Giữ nguyên hai artifact ngưỡng recall-v2, weights, dataset/gold và policy.

| Policy | Phiên bản | Precision | Recall | F1 | TP | FP | FN | Phủ kín |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | Recall v2 | 91.97% | 65.76% | 76.69% | 722 | 63 | 376 | 70.22% |
| all | Completion v3 | 93.60% | 66.58% | 77.81% | 731 | 50 | 367 | 69.76% |
| legal | Recall v2 | 96.45% | 84.92% | 90.32% | 597 | 22 | 106 | 87.77% |
| legal | Completion v3 | 98.38% | 86.49% | 92.05% | 608 | 10 | 95 | 87.48% |

- all: 3 câu bị chặn; vùng cần giữ bị che 0/0. Gold trước đúng nhưng sau chưa đúng: 10; gold mới khớp đúng: 19. Chi tiết lưu trong comparison.json.
- legal: 1 câu bị chặn; vùng cần giữ bị che 0/395. Gold trước đúng nhưng sau chưa đúng: 10; gold mới khớp đúng: 21. Chi tiết lưu trong comparison.json.

## Dev và kiểm thử

Trên 978 dev legal: Recall 88.19% → 90.47%; F1 92.19% → 94.15%. Dev/test đều chạy source cuối cùng.

505 kiểm thử đã qua. Không đổi ngưỡng để tạo mức tăng này. Có regression theo từng gold; xem cùng chỉ số phủ kín, không chỉ F1.

`.env` vẫn dùng legal/structured-v1 với artifact recall-v2. Code mới được gắn vào nhánh này; cần restart tiến trình để nạp source/fingerprint mới.

Dataset tổng hợp đã từng được xem kết quả; chưa phải holdout thực có reviewer độc lập.

- [Chi tiết thay đổi và cách chạy](../../../../app/team-4.2/docs/PII_COMPLETION_V3.md)
- [So sánh có kiểm tra provenance](comparison.json)
- [Test legal](enhanced-legal-test/report.json) / [Test all](enhanced-all-test/report.json)
- [Chấm nới lỏng cùng tiêu chí](relaxed/SUMMARY.md)
