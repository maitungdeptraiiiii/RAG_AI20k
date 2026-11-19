# BigMed — benchmark nới lỏng v1

Chấm lại dự đoán đã lưu; không chạy lại hoặc thay đổi model, threshold hay gold.

Gộp nhãn tên/địa chỉ; chấp nhận biên thừa khoảng trắng/dấu câu nếu che kín giá trị. Che thiếu hoặc che lấn sang chữ khác vẫn sai. Ghép đúng loại, một-một.

Điểm chính là main. Ambiguous dùng cờ mơ hồ gốc và được tách trước; stress gồm OCR giãn ký tự, Unicode NFD, bỏ dấu, long_tail, near_window_boundary còn lại. Ba nhóm không trùng nhau. Overall giữ toàn bộ mẫu.

| Cấu hình / dự đoán | Nhóm | Câu | P nới | R nới | F1 nới | F1 exact cùng nhóm/nhãn gộp | Phủ kín | Precision ký tự | Câu âm bị che / tổng âm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| enhanced-legal-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-legal-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-legal-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-legal-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-legal-test / application | main | 531 | 98.78% | 90.79% | 94.61% | 94.61% | 91.46% | 99.96% | 0/210 |
| enhanced-legal-test / application | stress | 220 | 99.31% | 86.67% | 92.56% | 91.91% | 86.67% | 99.96% | 0/55 |
| enhanced-legal-test / application | ambiguous | 227 | 95.38% | 66.67% | 78.48% | 78.48% | 69.89% | 100.00% | 0/138 |
| enhanced-legal-test / application | overall | 978 | 98.54% | 86.63% | 92.20% | 92.05% | 87.48% | 99.96% | 0/403 |
| enhanced-all-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-all-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-all-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-all-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-all-test / application | main | 531 | 95.69% | 82.92% | 88.85% | 88.27% | 84.88% | 99.58% | 4/120 |
| enhanced-all-test / application | stress | 220 | 94.74% | 73.64% | 82.86% | 82.35% | 75.91% | 99.84% | 0/0 |
| enhanced-all-test / application | ambiguous | 227 | 86.99% | 33.86% | 48.75% | 48.75% | 38.61% | 100.00% | 0/0 |
| enhanced-all-test / application | overall | 978 | 94.11% | 66.94% | 78.23% | 77.81% | 69.76% | 99.70% | 4/120 |

- enhanced-legal-test: availability 99.90%; 1 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.
- enhanced-all-test: availability 99.69%; 3 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.

Exact trong bảng dùng cùng nhãn gộp và cùng nhóm để thấy riêng ảnh hưởng của nới biên. Điểm strict 54 nhãn gốc và strict ứng dụng toàn bộ vẫn lưu trong `original_strict` của từng report.json. Che nhầm ký tự và che các giá trị cần giữ ở legal được lưu riêng trong report.

Đây là phân tích hậu kiểm trên test đã xem kết quả, dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn; không coi điểm mới là kết quả trên holdout độc lập hay điểm strict 54 nhãn.
