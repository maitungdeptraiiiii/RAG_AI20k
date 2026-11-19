# Cải thiện Recall — v2

Cùng 978 câu test, cùng gold và cách chấm strict. Ngưỡng được chọn theo F2 trên dev, Precision tối thiểu 85% khi chọn. Không sửa weights.

| Policy | Cấu hình | Precision | Recall | F1 | TP | FP | FN | Câu bị chặn |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | Trước | 87.53% | 38.34% | 53.32% | 421 | 60 | 677 | 32 |
| all | Recall v2 | 91.97% | 65.76% | 76.69% | 722 | 63 | 376 | 3 |
| legal | Trước | 87.23% | 46.66% | 60.80% | 328 | 48 | 375 | 31 |
| legal | Recall v2 | 96.45% | 84.92% | 90.32% | 597 | 22 | 106 | 1 |

- all: availability 99.69%; vùng cần giữ bị che 0/0. Các câu bị chặn vẫn tính trong mẫu/FN.
- legal: availability 99.90%; vùng cần giữ bị che 0/395. Các câu bị chặn vẫn tính trong mẫu/FN.

444 kiểm thử regression đã qua. Các giới hạn và fail-closed vẫn giữ; không coi request bị chặn là che thành công.

`.env` ứng dụng đã trỏ sang artifact recall-v2 của legal. Cần khởi động lại tiến trình để nạp cấu hình mới.

Dữ liệu v2 là tổng hợp đã từng được xem kết quả; đây là regression, chưa phải holdout thực có reviewer độc lập.

- [Hướng dẫn, thay đổi và lệnh chạy lại](../../../../app/team-4.2/docs/PII_RECALL_V2.md)
- [Chi tiết và kiểm tra provenance](comparison.json)
- [Test legal](enhanced-legal-test/report.json) / [Test all](enhanced-all-test/report.json)
- [Đối chiếu chấm nới lỏng](relaxed-comparison/SUMMARY.md)
- [Cấu hình legal](profiles/legal.env.example) / [Cấu hình all](profiles/all.env.example)
