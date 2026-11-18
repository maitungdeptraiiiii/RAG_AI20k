# Baseline OCR Lux A2.0 — thử nghiệm lưu để đối chiếu

**PDF mới dùng [pipeline OCR dùng chung](../../../app/team-4.1/docs/OCR.md).**
Thư mục này chỉ phục vụ tái dựng baseline Lux A2.0 2019 và đọc bằng chứng của
các thử nghiệm ngày 2026-11-16; không phải đường ingest đang phục vụ chatbot.

Bản chữ Lux A sau lượt đối chiếu đầy đủ và gói bàn giao hiện tại:

- [Review 108 trang](../../../reports/week-03/team-4.1/ocr-review-20261117/detailed-lux-a/README.md).
- [Corpus handoff 2026-11-18](../../../reports/week-03/team-4.1/corpus-handoff-20261118/README.md).

## Code còn giữ và lý do

| File | Vai trò |
|---|---|
| `layout_v2.py`, `hybrid_book.py`, `prepare_review.py` | Dựng baseline `review-ready` được dùng trước khi áp các corrections mới |
| `auto_tables.py`, `table_grid.py`, `layout_repair.py` | Helper được baseline import; không xóa như code thừa |
| `run.py`, `text_pilot.py` | Có helper chuẩn hóa, căn chỉnh và đường dẫn được baseline import; giữ cả gold và kết quả thử nghiệm |
| `audit_bundle.py` | Kiểm identity, trang, tọa độ và liên kết của baseline |
| `sweep_review.py`, `render_sweep_proofs.py` | Dựng lại danh sách nghi vấn và ảnh đối chứng đã ghi trong báo cáo cũ |
| `source_corrections.json`, `reviewed/`, `sweep_decisions.json` | Corrections và bản chép theo nguồn của baseline; không phải facts đã được duyệt |

`full_book.py` (bản nháp cắt cột cố định) và `refine_cells.py` (thử OCR ô riêng
trang 94–95) đã bỏ vì không được baseline hay pipeline hiện tại import và đã
được thay bằng luồng dùng chung. Các báo cáo cũ nhắc chúng là lịch sử thí nghiệm,
không phải hướng dẫn chạy hiện tại. Có thể xem lại từ nhánh backup
`backup/team-4.1/w03-corpus-before-cleanup-20261118` ở máy này.

## Tái dựng baseline Lux A

Chạy từ gốc repo bằng Python venv app, với Tesseract/model đã chuẩn bị như
[hướng dẫn OCR](../../../app/team-4.1/docs/OCR.md). Cài dependency thử nghiệm
trong môi trường riêng theo [requirements OCR dùng chung](../../../app/team-4.1/requirements-ocr.txt);
không tự tải model hoặc
cài đè môi trường app. Khi dependency nằm ngoài venv cần đặt `PYTHONPATH` và
`LD_LIBRARY_PATH` phù hợp với máy.

1. `layout_v2.py --tesseract <path> --best-data <tessdata_best> --fast-data <tessdata_cũ>`
2. `hybrid_book.py --models <thư_mục_model_PP-OCRv5>`
3. `prepare_review.py`
4. `sweep_review.py`, `render_sweep_proofs.py`, rồi `audit_bundle.py`

Các script này có đường dẫn và layout riêng Lux A. Không chạy trên PDF mới,
không ghi đè raw hoặc ghi chú review đang dùng. Đầu vào/model/output lớn ở
`data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/` không nằm trong Git.
Muốn tái lập chính xác một kết quả lịch sử phải dùng đúng code/model/hash từ
snapshot đó; việc dọn script không thay hash hoặc nội dung artifact đã chốt.

`review-ready/pages/pdf-NNN/reviewed.txt` là baseline đã biên tập;
`text.txt` và geometry giữ bản trước các sửa trực tiếp. Corrections mới phải
được áp qua `scripts.curate_ocr_transcripts` với chọn baseline tường minh.
Không dùng raw `text.txt` thay cho `reviewed.txt` khi dựng bản review mới.

## Giới hạn của thử nghiệm

Không dùng LLM/VLM. Gold do trợ lý chép, chưa review độc lập; điểm exact/CER
trong các JSON là kết quả phát triển trên mẫu nhỏ, không đo accuracy toàn cuốn.
Trang 95 đã được dùng chỉnh cấu hình nên tên `holdout-gold.json` chỉ còn ý nghĩa
lịch sử. Không suy năm/phiên bản xe, đơn vị hoặc giá trị từ caption/bảng mờ.
Sơ đồ cầu chì PDF107 chưa xác minh; xem trạng thái loại khỏi retrieval trong
gói bàn giao mới. Nhãn complete/audit đạt không thay thế người duyệt bản chữ.
