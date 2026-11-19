# Sửa review PR #58

Các điểm 1–10 đều có phần hợp lý và đã được xử lý; không dùng metrics retrieval
trial cũ để tuyên bố chất lượng của chunk production sau thay đổi.

| Điểm | Thay đổi |
|---|---|
| 1 | Trial và production dùng cùng `clean_transcript`/`_blocks`: bỏ marker đầu trang, NFC, NUL; kiểm đủ 540 trang. |
| 2 | Cờ OCR chỉ chọn parser ingest, không đổi hash API/tool data; CLI có `--no-reviewed-ocr` để ghi đè env. |
| 3 | Hash chung giữ như native (`03375488` với config hiện tại). Revision OCR nằm trong `document_processing` theo doc/config. |
| 4 | Revision phủ dữ liệu tài liệu, parser và module cleanup/block dùng chung; sửa helper được nhận diện. |
| 5 | Render lệch SHA tham chiếu báo lỗi trước ghi file/DB; file được ghi atomic. |
| 6 | 540 transcript/log, manifest và crop plan nằm trong `app/team-4.1/resources/ocr`. Runtime không đọc reports/experiments; bỏ bộ pilot Lux A dư trong experiments. Báo cáo/corrections lịch sử giữ làm bằng chứng theo phạm vi bàn giao đã được yêu cầu. |
| 7 | OCR/handoff/trial-store/curator đọc ghi UTF-8 tường minh; output văn bản dùng LF. |
| 8 | Dùng `validate.checksum_file`, writer atomic hiện có dùng temp riêng cho từng lần ghi; kiểm ghi đồng thời. |
| 9 | Dedupe warning trong `validate_parsed` cho mọi parser; bỏ nhánh marker hardcode/dedupe riêng trong pipeline/preparer. |
| 10 | Không dựng catalog để tính hash API; một catalog cho pipeline, cache tra cứu bounded theo document, source được validate ở biên một lần trong luồng chung. Gọi parser/figure processor trực tiếp vẫn có validation. |

## Cập nhật môi trường đã nạp bản cũ

Từ `app/team-4.1`:

```bash
alembic upgrade head
```

Sau đó chạy prepare/ingest/index theo Data Quickstart, bỏ ghim
`CHUNK_CONFIG_HASH` của profile OCR cũ và restart backend. Đây là migration một
lần từ bản có hash OCR toàn corpus. Không tự relabel chunk/snapshot cũ thành
config mới. Nếu nguồn native chưa có bộ chunk của config chuẩn, cần ingest
nguồn đó khi chuyển lần đầu. Về sau bật/tắt OCR không đổi config native.

Khi revision OCR đổi, thay chunk và xóa vector cũ của đúng doc/config trong
transaction; chạy `build_index` để tạo vector mới. Cùng revision nhưng output
khác vẫn bị từ chối. Nếu ghi thất bại, chunk/revision cũ được rollback cùng nhau.

Migration chỉ tạo bảng revision; không tự chỉnh/xóa corpus trong DB đang phục vụ.
Các kiểm tra PostgreSQL chạy trong schema tạm tự xóa và dùng provider giả.

## Kiểm chứng

- Ruff sạch; 743 unit tests qua.
- 16 integration tests PostgreSQL qua: revision từng tài liệu, giữ chunk/vector
  native, rollback, migration và ingest/index/chat chung. API trong test tắt
  `REVIEWED_OCR` vẫn đọc được tài liệu đã ingest bằng OCR.
- Kiểm toàn bộ 540 transcript sau cleanup: NFC, không còn marker đầu trang nguồn.
- App-only smoke (chỉ `src` + `resources`, PDF nguồn): đọc 214 trang Fadil và
  render 237 PNG đúng SHA, không có `reports` hoặc `experiments`.

Không chạy lại ablation/retrieval bằng provider thật trong lượt sửa này.
Báo cáo số liệu cũ được giữ dưới dạng lịch sử, không dùng để tuyên bố metrics mới.
