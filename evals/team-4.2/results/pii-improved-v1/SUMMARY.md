# BigMed: cải thiện Precision / Recall / F1

Ngày chạy: 17/11/2026. So sánh trên cùng 978 câu test, gold và policy không đổi. Chọn ngưỡng bằng dev, đóng băng trước test. Không fine-tune checkpoint.

## Strict — toàn bộ 978 câu

| Policy | Cấu hình | Precision | Recall | F1 | TP | FP | FN |
|---|---|---:|---:|---:|---:|---:|---:|
| all | Trước | 44,38% | 27,69% | 34,10% | 304 | 381 | 794 |
| all | Cải tiến structured-v1 | 87,53% | 38,34% | 53,32% | 421 | 60 | 677 |
| legal | Trước | 41,46% | 31,44% | 35,76% | 221 | 312 | 482 |
| legal | Cải tiến structured-v1 | 87,23% | 46,66% | 60,80% | 328 | 48 | 375 |

## Nới lỏng v1 — toàn bộ 978 câu

Dùng cùng tiêu chí relaxed-v1 cho cả trước và sau; không lấy điểm main thay điểm overall.

| Policy | Cấu hình | Precision | Recall | F1 |
|---|---|---:|---:|---:|
| all | Trước | 46,42% | 28,96% | 35,67% |
| all | Cải tiến | 89,19% | 39,07% | 54,34% |
| legal | Trước | 43,53% | 33,00% | 37,54% |
| legal | Cải tiến | 88,56% | 47,37% | 61,72% |

## Khả năng xử lý và giới hạn

- all: 946/978 câu xử lý thành công (96,73%); 32 safe errors. Các câu bị chặn vẫn nằm trong phép đo với dự đoán rỗng. Không có gold vùng cần giữ ở policy all.
- legal: 947/978 câu xử lý thành công (96,83%); 31 safe errors. Các câu bị chặn vẫn nằm trong phép đo với dự đoán rỗng. Vùng cần giữ bị che: 0/395.
- 422 kiểm thử unit/integration/regression đã qua; sau thay đổi báo cáo, 25 kiểm thử liên quan đã qua lại. Hai lượt test dùng checkpoint BigMed thật, CUDA float16, offline. Không đổi weights, gold hoặc `.env` đang phục vụ.
- Raw 54 của BigMed vẫn F1 25%; mức tăng thuộc pipeline kết hợp, nhận diện trường, chuẩn hóa và ngưỡng từng nhãn.
- Dữ liệu v2 tổng hợp đã lộ kết quả từ trước. Đây là regression, chưa phải holdout người dùng thực có reviewer độc lập. Recall vẫn còn thấp; chưa giải quyết hết bỏ sót.

## Artifact

- [Hướng dẫn và lệnh chạy lại](../../../../app/team-4.2/docs/PII_IMPROVEMENT_V1.md)
- [Test all](enhanced-all-test/report.json) / [Test legal](enhanced-legal-test/report.json)
- [Ngưỡng dev all](calibration-all-dev/thresholds.json) / [Ngưỡng dev legal](calibration-legal-dev/thresholds.json)
- [Profile staging all](profiles/all.env.example) / [Profile staging legal](profiles/legal.env.example)
- [Đối chiếu relaxed cùng tiêu chí](relaxed-comparison/SUMMARY.md)
- [Kiểm tra tính nhất quán](validation.json)