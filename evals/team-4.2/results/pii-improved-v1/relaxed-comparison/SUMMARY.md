# BigMed — benchmark nới lỏng v1

Chấm lại dự đoán đã lưu; không chạy lại hoặc thay đổi model, threshold hay gold.

Gộp nhãn tên/địa chỉ; chấp nhận biên thừa khoảng trắng/dấu câu nếu che kín giá trị. Che thiếu hoặc che lấn sang chữ khác vẫn sai. Ghép đúng loại, một-một.

Điểm chính là main. Ambiguous dùng cờ mơ hồ gốc và được tách trước; stress gồm OCR giãn ký tự, Unicode NFD, bỏ dấu, long_tail, near_window_boundary còn lại. Ba nhóm không trùng nhau. Overall giữ toàn bộ mẫu.

| Cấu hình / dự đoán | Nhóm | Câu | P nới | R nới | F1 nới | F1 exact cùng nhóm/nhãn gộp | Phủ kín | Precision ký tự | Câu âm bị che / tổng âm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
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
| enhanced-all-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-all-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-all-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-all-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-all-test / application | main | 531 | 95.21% | 49.47% | 65.11% | 64.17% | 50.89% | 99.84% | 0/120 |
| enhanced-all-test / application | stress | 220 | 66.67% | 32.73% | 43.90% | 42.68% | 35.45% | 97.96% | 0/0 |
| enhanced-all-test / application | ambiguous | 227 | 97.53% | 25.00% | 39.80% | 38.79% | 25.63% | 99.85% | 0/0 |
| enhanced-all-test / application | overall | 978 | 89.19% | 39.07% | 54.34% | 53.32% | 40.53% | 99.46% | 0/120 |
| enhanced-legal-test / raw_canonical | main | 531 | 53.73% | 32.03% | 40.13% | 37.90% | 33.81% | 99.63% | 0/120 |
| enhanced-legal-test / raw_canonical | stress | 220 | 15.20% | 17.27% | 16.17% | 15.32% | 19.55% | 98.85% | 0/0 |
| enhanced-legal-test / raw_canonical | ambiguous | 227 | 56.00% | 13.29% | 21.48% | 20.46% | 14.56% | 99.47% | 0/0 |
| enhanced-legal-test / raw_canonical | overall | 978 | 39.39% | 23.68% | 29.58% | 27.99% | 25.41% | 99.46% | 0/120 |
| enhanced-legal-test / application | main | 531 | 96.23% | 51.69% | 67.25% | 66.96% | 53.26% | 99.90% | 0/210 |
| enhanced-legal-test / application | stress | 220 | 64.89% | 36.97% | 47.10% | 45.56% | 40.00% | 97.81% | 0/55 |
| enhanced-legal-test / application | ambiguous | 227 | 97.67% | 45.16% | 61.76% | 58.82% | 46.24% | 99.80% | 0/138 |
| enhanced-legal-test / application | overall | 978 | 88.56% | 47.37% | 61.72% | 60.80% | 49.22% | 99.44% | 0/403 |

- bigmed-hybrid-all: availability 100.00%; 0 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.
- bigmed-hybrid-legal: availability 100.00%; 0 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.
- enhanced-all-test: availability 96.73%; 32 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.
- enhanced-legal-test: availability 96.83%; 31 safe errors. Các câu bị chặn vẫn tính trong mẫu với dự đoán rỗng.

Exact trong bảng dùng cùng nhãn gộp và cùng nhóm để thấy riêng ảnh hưởng của nới biên. Điểm strict 54 nhãn gốc và strict ứng dụng toàn bộ vẫn lưu trong `original_strict` của từng report.json. Che nhầm ký tự và che các giá trị cần giữ ở legal được lưu riêng trong report.

Đây là phân tích hậu kiểm trên test đã xem kết quả, dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn; không coi điểm mới là kết quả trên holdout độc lập hay điểm strict 54 nhãn.
