# BigMed — benchmark nới lỏng v1

Chấm lại dự đoán đã lưu; không chạy lại hoặc thay đổi model, threshold hay gold.

Gộp nhãn tên/địa chỉ; chấp nhận biên thừa khoảng trắng/dấu câu nếu che kín giá trị. Che thiếu hoặc che lấn sang chữ khác vẫn sai. Ghép đúng loại, một-một.

Điểm chính là main. Ambiguous dùng cờ mơ hồ gốc và được tách trước; stress gồm OCR giãn ký tự, Unicode NFD, bỏ dấu, long_tail, near_window_boundary còn lại. Ba nhóm không trùng nhau. Overall giữ toàn bộ mẫu.

| Cấu hình / dự đoán | Nhóm | Câu | P nới | R nới | F1 nới | F1 exact cùng nhóm/nhãn gộp | Phủ kín | Precision ký tự | Câu âm bị che / tổng âm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| enhanced-all-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-all-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-all-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-all-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-all-test / application | main | 531 | 95.32% | 83.27% | 88.89% | 88.13% | 85.77% | 99.27% | 4/120 |
| enhanced-all-test / application | stress | 220 | 94.74% | 73.64% | 82.86% | 80.82% | 75.91% | 99.73% | 0/0 |
| enhanced-all-test / application | ambiguous | 227 | 83.74% | 32.59% | 46.92% | 45.56% | 38.61% | 99.83% | 0/0 |
| enhanced-all-test / application | overall | 978 | 93.38% | 66.76% | 77.85% | 76.69% | 70.22% | 99.45% | 4/120 |
| enhanced-legal-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-legal-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-legal-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-legal-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-legal-test / application | main | 531 | 98.54% | 90.79% | 94.50% | 94.27% | 91.91% | 99.66% | 0/210 |
| enhanced-legal-test / application | stress | 220 | 99.31% | 86.67% | 92.56% | 89.97% | 86.67% | 99.83% | 0/55 |
| enhanced-legal-test / application | ambiguous | 227 | 89.23% | 62.37% | 73.42% | 69.62% | 69.89% | 99.79% | 0/138 |
| enhanced-legal-test / application | overall | 978 | 97.74% | 86.06% | 91.53% | 90.32% | 87.77% | 99.72% | 0/403 |

- enhanced-all-test: availability 99.69%; 3 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.
- enhanced-legal-test: availability 99.90%; 1 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.

Exact trong bảng dùng cùng nhãn gộp và cùng nhóm để thấy riêng ảnh hưởng của nới biên. Điểm strict 54 nhãn gốc và strict ứng dụng toàn bộ vẫn lưu trong `original_strict` của từng report.json. Che nhầm ký tự và che các giá trị cần giữ ở legal được lưu riêng trong report.

Đây là phân tích hậu kiểm trên test đã xem kết quả, dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn; không coi điểm mới là kết quả trên holdout độc lập hay điểm strict 54 nhãn.
