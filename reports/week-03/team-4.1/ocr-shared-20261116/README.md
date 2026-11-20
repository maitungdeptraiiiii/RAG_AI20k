# Pipeline OCR dùng chung — kết quả ngày 2026-11-16

Đã triển khai pipeline nhận PDF/cấu hình/output theo tài liệu và chạy toàn bộ
Fadil + Lux SA2.0 bằng cùng code. Lux A2.0 đã review trước đây được giữ nguyên.
Các bộ mới là **OCR draft để review**, chưa có correction đọc tay theo từng cuốn,
chưa phải facts đã xác minh hay corpus đã phát hành.

| Tài liệu | Trang PDF đã xử lý | Audit artifact/nguồn | Human review |
|---|---:|---|---|
| fadil-2019-caec6dfd | 214/214 | đạt | chưa duyệt |
| lux-sa2-0-2019-459e41a8 | 218/218 | đạt | chưa duyệt |

Tổng hai cuốn mới: 432 trang PDF.
Mỗi bộ có READY.md, ảnh nguồn, TXT/TSV Tesseract, JSON PP-OCR, tọa độ và cảnh báo.
Bộ Lux A cũ 108 trang vẫn riêng; không chạy lại hoặc tự áp correction của nó sang
hai bộ mới.

## Thay đổi code

- Thêm `src/ingestion/ocr/` với contract/cache, geometry và runner. Không chứa
  đường dẫn tài liệu, số trang hoặc correction Lux A hardcode.
- Thêm CLI `scripts.ocr_pdf`, `scripts.audit_ocr`; input/output/doc-id và model
  được chỉ định tường minh. Cấu hình/correction bị khóa theo doc-id + checksum;
  output khác nguồn/cấu hình bị từ chối. Hash cả code/model trong run identity.
- Phân biệt trang đơn/trang đôi; nhận diện ba cột Fadil từ nét phân cách mảnh.
  Không nhận nhầm nền cảnh báo rộng thành đường chia cột. Giữ nguồn toàn trang
  mặc định, không bê crop Lux A sang tài liệu khác.
- Xử lý nhiều trang bằng process riêng, checkpoint kiểm hash, tiếp tục được từ
  subset sang full. Ghi chú READY.md của người review không bị xóa khi chạy lại.
- Mặc định conservative với số: lưu bất đồng giữa hai engine, không tự coi số
  của PP-OCR là đúng. Khoảng trắng chỉ được chèn khi skeleton chữ/số giống nhau,
  không đổi chữ/số/dấu câu hoặc tách bên trong một số/thập phân.
- Chữ Tesseract chưa được detector ghép và chữ trong hình/lề được giữ riêng để
  review, có raw và tọa độ; không đưa glyph rác vào đoạn hướng dẫn một cách mù.
- Dependency OCR tùy chọn ở requirements-ocr.txt, không nạp tự động khi chạy API
  hay ingest. Không đổi .env, DB, index, catalog hoặc đường agent.

## Kiểm tra

17 unit tests đạt: correction không dùng chéo doc-id/bytes nguồn, legacy Lux
correction bị từ chối, sai số lần khớp báo lỗi, checkpoint hỏng phải làm lại,
người dùng sửa notes không bắt OCR lại, không đọc artifact ngoài output, giới hạn
trang, trang đơn/đôi, ba cột, nền cảnh báo, và không đổi số khi sửa khoảng trắng.
Ruff và kiểm whitespace đạt. Đã chạy mẫu thực tế, xem ảnh Fadil PDF25 và Lux SA2.0
PDF31, sau đó chạy toàn cuốn. Audit subset báo incomplete đúng như kỳ vọng.

Audit cuối hai bộ xác nhận đủ trang, nguồn SHA256 khớp, identity không lẫn cuốn,
hash artifact hợp lệ, bbox nằm trong PDF và link review không hỏng. Không có
correction nguồn nào được nạp cho hai cuốn mới. Chi tiết cấu hình, hash và số cảnh
báo trong summary.json của báo cáo này và audit.json từng bộ.

**Audit không đo độ chính xác chữ/số.** Các mẫu vẫn có lỗi dấu, từ dính và tham
chiếu trang; các chỗ bất đồng số/mã được gắn cờ. Cần review bảng, cảnh báo và mã
trước khi dùng làm facts/RAG. Không suy năm xe/phiên bản từ tên file. Chưa đánh giá
WER/CER độc lập cho Fadil/Lux SA2.0; không gọi 17 unit tests là điểm OCR accuracy.

## Mở kết quả

Mục lục chung local:
`data/team-4.1/processed/ocr/READY.md`

Hai bộ mới:

- `data/team-4.1/processed/ocr/fadil-2019-caec6dfd/shared-v1/READY.md`
- `data/team-4.1/processed/ocr/lux-sa2-0-2019-459e41a8/shared-v1/READY.md`

Hướng dẫn tái lập: `app/team-4.1/docs/OCR.md`. Code commit a1bda29; artifact lớn
ở processed local không được commit. Các thư mục v1/v2/v3 là các lượt thử trước,
không phải bộ bàn giao. Không trộn kết quả/correction giữa các version.
