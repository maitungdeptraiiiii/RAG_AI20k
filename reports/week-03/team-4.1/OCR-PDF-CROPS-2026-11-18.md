# Ảnh minh họa PDF OCR đã chốt

Dùng bộ cắt vùng PDF cũ, lọc vùng chủ yếu có chữ bằng geometry OCR, cắt sát hình
và kiểm lại ảnh sau cắt. Đây là cách v12 đã được Huy xem và chốt. Không dùng
VLM, không lấy từng bitmap rời. Bộ cắt native PDF/HTML giữ nguyên.

## Luồng dùng chung

Theo [Data Quickstart](../../../app/team-4.1/docs/DATA-QUICKSTART.md):

- Text/log nằm trong `app/team-4.1/resources/ocr/<doc_id>/`.
- Các vùng ảnh đã chốt nằm trong `app/team-4.1/resources/ocr/crops.json`, gắn SHA PDF.
- `ingest --skip-figures` tái tạo/tái sử dụng ảnh đã chốt và ghi metadata `Figure`.
- PNG nằm tại `$DATA_DIR/processed/figures/<doc_id>/fig-NNN-KK.png`, cùng hệ lưu ảnh cũ.
- NNN là trang PDF vật lý; mỗi ảnh có bbox và SHA256, không tự sinh caption/callout.

| Tài liệu | Ảnh đã chọn |
|---|---:|
| Fadil | 237 |
| Lux A | 187 |
| Lux SA | 191 |
| Tổng | 615 |

615/615 PNG trong thư mục chuẩn đã đối chiếu SHA với bộ v12. Các sơ đồ chưa
xác minh chỉ là asset tham khảo; bước lưu ảnh không đưa chúng lại vào retrieval
hoặc duyệt dữ kiện. Nội dung text OCR được kiểm và quản lý revision riêng.

## Đối chiếu trên máy Huy

Giữ `data/team-4.1/processed/image-spike/ocr-filtered-cutter-v12/REVIEW.html` làm
màn hình xem lại bộ đã chốt. `REJECTED.html` dùng ảnh tại
`image-spike/ocr-original-cutter-v1/`; thư mục gốc này được giữ để các liên kết
đối chiếu không hỏng. Các gallery v6/v9 và spike PDF native cũ đã bỏ.

Gallery và PNG sinh trên máy không được commit. Người clone chạy ingest theo
Quickstart để tạo ảnh, không phải chép các thư mục spike.

## Khi thêm PDF mới

Chạy OCR theo [OCR.md](../../../app/team-4.1/docs/OCR.md), dùng
`scripts.audit_pdf_captions --ocr-only` để lấy vùng của bộ cắt cũ rồi
`scripts.filter_pdf_crops` với geometry đúng nguồn. Bộ lọc xuất `crop-plan.json`
để đăng ký vào resources sau khi chốt vùng. Không dùng tọa độ của nguồn khác.

Lọc vùng vẫn theo quy tắc, chưa có chứng nhận precision/recall cho mọi PDF mới.
Các lượt hiệu chỉnh và ví dụ trước đây có trong lịch sử Git; không dùng các
số lượng vùng cắt hay test chức năng để tuyên bố độ chính xác OCR.
