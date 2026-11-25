# BigMed — benchmark nới lỏng v1

Chấm lại dự đoán đã lưu; không chạy lại hoặc thay đổi model, threshold hay gold.

Gộp nhãn tên/địa chỉ; chấp nhận biên thừa khoảng trắng/dấu câu nếu che kín giá trị. Che thiếu hoặc che lấn sang chữ khác vẫn sai. Ghép đúng loại, một-một.

Điểm chính là main. Ambiguous dùng cờ mơ hồ gốc và được tách trước; stress gồm OCR giãn ký tự, Unicode NFD, bỏ dấu, long_tail, near_window_boundary còn lại. Ba nhóm không trùng nhau. Overall giữ toàn bộ mẫu.

| Cấu hình / dự đoán | Nhóm | Câu | P nới | R nới | F1 nới | F1 exact cùng nhóm/nhãn gộp | Phủ kín | Precision ký tự | Câu âm bị che / tổng âm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bigmed-model-all / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| bigmed-model-all / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| bigmed-model-all / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| bigmed-model-all / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| bigmed-model-all / application | main | 531 | 57.74% | 31.85% | 41.06% | 38.76% | 33.99% | 99.61% | 0/120 |
| bigmed-model-all / application | stress | 220 | 15.45% | 17.27% | 16.31% | 15.45% | 19.55% | 98.82% | 0/0 |
| bigmed-model-all / application | ambiguous | 227 | 55.13% | 13.61% | 21.83% | 20.81% | 14.87% | 99.48% | 0/0 |
| bigmed-model-all / application | overall | 978 | 41.01% | 23.68% | 30.02% | 28.41% | 25.59% | 99.45% | 0/120 |
| bigmed-hybrid-all / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| bigmed-hybrid-all / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| bigmed-hybrid-all / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| bigmed-hybrid-all / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| bigmed-hybrid-all / application | main | 531 | 63.29% | 38.97% | 48.24% | 46.04% | 41.10% | 99.71% | 0/120 |
| bigmed-hybrid-all / application | stress | 220 | 17.13% | 19.55% | 18.26% | 17.41% | 21.82% | 98.98% | 0/0 |
| bigmed-hybrid-all / application | ambiguous | 227 | 63.64% | 17.72% | 27.72% | 26.73% | 18.99% | 99.69% | 0/0 |
| bigmed-hybrid-all / application | overall | 978 | 46.42% | 28.96% | 35.67% | 34.10% | 30.87% | 99.59% | 0/120 |
| bigmed-hybrid-legal / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| bigmed-hybrid-legal / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| bigmed-hybrid-legal / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| bigmed-hybrid-legal / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| bigmed-hybrid-legal / application | main | 531 | 66.17% | 40.00% | 49.86% | 47.90% | 42.25% | 99.58% | 1/210 |
| bigmed-hybrid-legal / application | stress | 220 | 14.86% | 20.00% | 17.05% | 16.02% | 22.42% | 96.37% | 2/55 |
| bigmed-hybrid-legal / application | ambiguous | 227 | 50.00% | 22.58% | 31.11% | 28.15% | 24.73% | 99.66% | 0/138 |
| bigmed-hybrid-legal / application | overall | 978 | 43.53% | 33.00% | 37.54% | 35.76% | 35.28% | 99.08% | 3/403 |
| regex-all / application | main | 531 | 100.00% | 12.81% | 22.71% | 22.71% | 12.81% | 100.00% | 0/120 |
| regex-all / application | stress | 220 | 100.00% | 3.64% | 7.02% | 7.02% | 3.64% | 100.00% | 0/0 |
| regex-all / application | ambiguous | 227 | 100.00% | 4.75% | 9.06% | 9.06% | 4.75% | 100.00% | 0/0 |
| regex-all / application | overall | 978 | 100.00% | 8.65% | 15.93% | 15.93% | 8.65% | 100.00% | 0/120 |

Exact trong bảng dùng cùng nhãn gộp và cùng nhóm để thấy riêng ảnh hưởng của nới biên. Điểm strict 54 nhãn gốc và strict ứng dụng toàn bộ vẫn lưu trong `original_strict` của từng report.json. Che nhầm ký tự và che các giá trị cần giữ ở legal được lưu riêng trong report.

Đây là phân tích hậu kiểm trên test đã xem kết quả, dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn; không coi điểm mới là kết quả trên holdout độc lập hay điểm strict 54 nhãn.
