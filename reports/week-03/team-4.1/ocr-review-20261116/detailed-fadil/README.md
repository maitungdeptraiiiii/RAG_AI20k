# Fadil — hoàn tất lượt đối chiếu nguồn 2026-11-17

Đã xem ảnh nguồn **214/214 trang PDF**, đối chiếu chữ, số, bảng và hướng dẫn;
trang PDF 2 và 213 trắng. Đã xem lại ở độ phân giải cao hình cụm đồng hồ PDF 52
và hai sơ đồ hộp cầu chì PDF 172/174. **Trạng thái: bản nháp chờ Huy review độc
lập; chưa duyệt ingest vào DB/index hoặc trích facts.** Không có phép đo độ chính
xác ký tự; đây là lượt review của trợ lý, không thay thế nghiệm thu độc lập.

## Mở để kiểm với PDF

- [Bản đối chiếu local review-v18](../../../../../data/team-4.1/processed/ocr/fadil-2019-caec6dfd/review-v18/READY.md): chọn trang, xem ảnh và bản chữ. Có liên kết ảnh đầu vào độ phân giải cao tại từng trang.
- [PDF gốc](../../../../../data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf).
- `pdf-001.txt`…`pdf-214.txt`: 214 bản chữ được lưu Git, khớp byte với bản xuất local.
- [review-log.json](review-log.json): phạm vi đã xem, trang in, baseline và SHA trước/sau từng trang.
- [corrections.json](corrections.json): chuỗi sửa ràng buộc doc_id, SHA PDF và số lần khớp; giữ các sửa nguồn trước đó.
- [figure-evidence.json](figure-evidence.json): nguồn/crop và phạm vi kiểm lại các hình PDF 52/172/174.
- [source-anomalies.json](source-anomalies.json): 10 bất thường từ bản gốc cần phân biệt với lỗi OCR.
- [checks.json](checks.json): kết quả kiểm bản xuất và audit kỹ thuật.

Nên ưu tiên kiểm các nhóm sau:

| Trang PDF | Nội dung cần đối chiếu |
|---|---|
| 31, 33–35 | Cân nặng ghế trẻ em, các cột vị trí ghế và mã ISOFIX; PDF 31 có lỗi ngay trong bản gốc |
| 52, 172–176 | Biểu tượng đồng hồ; số vị trí cầu chì/rơ le và từng dòng mạch |
| 116, 140–141, 148, 152 | 9,1 m; −30°C; 30 phút; 3 đèn phanh; 3 cảm biến |
| 160–162, 187 | Dầu/bảo dưỡng, 5.000 km (3.000 dặm), tỉ lệ 1:1, −37°C, dây 16/25 mm² và trình tự hỗ trợ khởi động |
| 196–198 | Hai bảng bảo dưỡng: ô tròn rỗng/đặc, khoảng km/năm và 8 chú thích |
| 204–208 | Toàn bộ thông số động cơ, trọng lượng, kích thước, dung tích, áp suất lốp và nhiên liệu |

Các phần trong ngoặc vuông mô tả biểu tượng, ảnh hoặc ô gộp là ghi chú biên tập,
không phải nguyên văn PDF. Hình gốc vẫn là nguồn xác định vị trí/hình dạng.
Không suy thông số xe từ số minh họa trên màn hình. Không suy định mức dòng
điện cầu chì khi hình/bảng không ghi. Không gộp MT/CVT, kích thước lốp hay phiên
bản/năm xe thành một giá trị chung. Chưa xác minh đủ provenance năm/phiên bản
cho việc trích bảng facts; OCR đúng chữ không tự giải quyết việc này.

## Các sửa quan trọng

- Mở đầu/mục lục, nhãn NGUY HIỂM/CẢNH BÁO/CHÚ Ý và các bước bị mất số.
- Pin CR 2032; thời gian 30 giây; biểu tượng khóa, nút trên vô lăng, hướng gió.
- Hai mẫu radio: PHONE khác TONE/AUX; MP3/ID3/MPEG-1/FAT16/32; Bluetooth 9,1 m.
- Khởi động: vị trí 3, nhiệt độ −30°C, nguồn lưu điện 30 phút; phanh 3 đèn và đỗ xe 3 cảm biến.
- Cầu chì: kiểm bảng động cơ 1–49, relay 1–12, bảng táp lô 1–45, relay 1–4; giữ số mạch gắn đúng hàng.
- Bảo dưỡng: khôi phục từng ô ○/●, 240.000 km/5 năm, 60.000 km/2 năm, 160.000 km/10 năm và ghi rõ các chú thích.
- Thông số: 1399 cm³; 73 kW/6200; 120 và 128 N•m/4400 theo MT/CVT; 993/1379 kg cho bản 1.4 CVT; dài 3676 mm, rộng không gương 1632 mm, chiều dài cơ sở 2385 mm.
- Dầu 4,0 L; nhiên liệu 32 L; lực siết tối đa 140 Nm; tách hai dòng lốp/rim và từng cặp áp suất kPa/PSI. Mức tiêu thụ 5,85/7,11/5,11 Lít/100km; GCN 19KDR/000035.

## Bất thường cần chủ nguồn xác minh

Giữ nguyên các câu/giá trị in sai hoặc mâu thuẫn, không tự sửa theo suy đoán:

- PDF 31: “9 tới 8 kg”; crop nguồn xác nhận chữ 8, không tự đổi thành 18.
- PDF 75: tiêu đề Đầu phát âm thanh thứ hai vẫn dẫn tới 84.
- PDF 106: nút sang nội dung tiếp theo nhưng câu mô tả ghi “nội dung trước đó”.
- PDF 107/113: chữ lặp “tin tin” và “vào vào”.
- PDF 180: câu khuyên lắp cặp lốp mới phía trước mâu thuẫn với câu ưu tiên cầu sau.
- PDF 196/197: tiêu đề nói thời gian theo tháng, hàng bên dưới lại ghi Năm (1).
- PDF 171: tiêu đề “Kìm” nhưng thân bài in “Kim”, giữ cả hai cách viết theo nguồn.
- PDF 212: chữ lặp “đến đến”, xác nhận lại bằng crop nguồn độ phân giải cao.
- PDF 198: cặp “30 °C (90 °F)” không tương đương; giữ nguyên để xác minh.

## Code và kiểm tra

Lượt hoàn tất 104–214 **không đổi thuật toán OCR**; cập nhật bản chữ, corrections,
nhật ký và thêm [verify.py](verify.py) để tái kiểm file/hash/link. Code tách đầu
trang dùng tùy chọn `--separate-running-head`, mặc định tắt; bản này nhận diện
đầu trang ở 208 trang. Raw OCR và PDF gốc giữ nguyên.

214 bản chữ khớp byte với output; baseline SHA, SHA PDF, code/helper và chuỗi
corrections khớp. Audit raw đủ 214 trang, hash/tọa độ/liên kết đạt. Kiểm tính đủ
hàng đánh số trong bảng cầu chì đạt. Scoped Ruff cho script kiểm report đạt;
27 kiểm thử contract/review đã đạt ở commit đổi code OCR trước. Các kiểm tra
kỹ thuật này không chứng nhận 100% độ đúng nội dung.

Tái tạo từ gốc repository, chọn output mới nếu code/corrections thay đổi:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.review_ocr \
  --source data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf \
  --bundle data/team-4.1/processed/ocr/fadil-2019-caec6dfd/shared-v1 \
  --output /tmp/fadil-source-review \
  --corrections reports/week-03/team-4.1/ocr-review-20261116/detailed-fadil/corrections.json \
  --separate-running-head
```

Kiểm lại bản local đã xuất:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.audit_ocr \
  --source data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf \
  --bundle data/team-4.1/processed/ocr/fadil-2019-caec6dfd/shared-v1 \
  --require-complete > /tmp/fadil-raw-audit.json
app/team-4.1/.venv/bin/python reports/week-03/team-4.1/ocr-review-20261116/detailed-fadil/verify.py \
  --bundle data/team-4.1/processed/ocr/fadil-2019-caec6dfd/review-v18 \
  --raw-audit /tmp/fadil-raw-audit.json
```

Baseline theo trang: 1–48 dùng review-v6, 49–74 dùng review-v11, 75–103 dùng
review-v13, 104–214 dùng review-v14. Các hình kiểm lại dùng cùng baseline đã ghi,
SHA sau sửa được cập nhật. Thư mục output local có ảnh lớn không lưu Git;
corrections, 214 bản chữ và bằng chứng review được lưu Git.
