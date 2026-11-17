# OCR PDF dùng chung và bộ đối chiếu theo trang

CLI `scripts.ocr_pdf` nhận PDF và thư mục đầu ra tường minh; không đọc `.env`,
không ghi DB/index và không gọi LLM/VLM/dịch vụ OCR ngoài. Output là **bản nháp
để review**, không tự thành dữ kiện hay corpus đã phát hành. Hiện chạy Linux,
Python 3.11+; khóa thư mục bằng flock và worker dùng multiprocessing spawn.

## Cài và chạy

Dùng môi trường riêng với `requirements-ocr.txt`. Cần executable Tesseract,
model vie/eng và config xuất txt/tsv; ONNX detector PP-OCRv5 mobile và Latin
recognizer từ RapidOCR. Các model tải sẵn, không tự tải khi chạy CLI này.
Xem nguồn tải/hash ở phần dưới. Chạy lệnh từ `app/team-4.1/`:

```bash
python -m scripts.ocr_pdf \
  --source ../../data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf \
  --doc-id fadil-2019-caec6dfd \
  --output ../../data/team-4.1/processed/ocr/fadil-2019-caec6dfd/shared-v1 \
  --tesseract /path/to/tesseract \
  --tessdata /path/to/tessdata \
  --models /path/to/ppocr-models \
  --workers 4 --pages 1,25,100
```

Bỏ `--pages` để chạy toàn cuốn; không có số trang hardcode. Chạy lại cùng lệnh
để tiếp tục: checkpoint kiểm SHA256 tất cả artifact máy sinh trước khi bỏ qua
trang đã hoàn thành. Ghi chú người dùng trong READY.md được giữ, không làm trang
phải OCR lại. Không sửa TXT/TSV thô nếu định dùng checkpoint; tạo correction riêng.

- `--layout auto|single|spread`, auto xét tỷ lệ width/height >2 là trang đôi.
- `--crop X0 Y0 X1 Y1` trong [0,1] theo mỗi phần trang, mặc định 0 0 1 1 để giữ
  toàn bộ nội dung. Không dùng tỷ lệ cắt Lux A làm mặc định cho cuốn khác.
- `--dpi` 150–600; mặc định 300. Một helper sửa box prose hai cột chỉ bật ở 300 DPI;
  helper cột có đường phân cách chuyển tọa độ theo DPI đang dùng.
- `--numeric-policy conservative` là mặc định: giữ bản Tesseract, lưu PP-OCR và
  gắn cờ khi số/mã bất đồng; không chọn một cách đọc làm facts. `prefer-pp` là
  tùy chọn thử nghiệm, vẫn cần review và vẫn giữ hai bản đọc. Không áp dụng policy
  này để coi số của engine luôn đúng.
- `--workers` 1–8, mỗi worker có PDF và engine riêng; không dùng chung PyMuPDF qua
  thread. Chạy song song các tài liệu phải dùng output khác nhau.

Trong workspace hiện tại dependency OCR bổ sung nằm riêng `/tmp/huy-rapidocr`,
Tesseract giải nén trong `/tmp/huy-luxa-ocr`. Lệnh dùng thực tế có prefix:

```bash
PYTHONPATH=/tmp/huy-rapidocr \
LD_LIBRARY_PATH=/tmp/huy-luxa-ocr/root/usr/lib/x86_64-linux-gnu \
.venv/bin/python -m scripts.ocr_pdf \
  --source <PDF> --doc-id <ID> --output <OUTPUT> \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract \
  --tessdata /tmp/huy-luxa-ocr/best \
  --models /tmp/huy-rapidocr-models --workers 4
```

Thư mục /tmp không bền vững. Trên máy khác cần chuẩn bị runtime/model tương ứng;
không mặc định chỉ clone Git là có PDF/model/ảnh.

## Output và audit

```text
output/
  config.json       # SHA nguồn/model/code và cấu hình; đổi thì phải dùng output mới
  run-state.json    # running / failed / partial_draft / complete_draft
  manifest.json     # số trang thực và số trang hoàn tất, không đếm subset là full
  READY.md          # mục lục kiểm thủ công
  pages/pdf-NNN/
    source.png      # ảnh gốc toàn trang 110 DPI
    single.png      # hoặc left/right.png, vùng OCR ở DPI đã chọn
    single.txt      # text Tesseract nguyên bản
    single.tsv      # box/confidence Tesseract
    single-ppocr.json
    native.txt      # text có sẵn trong PDF, giữ làm bằng chứng
    raw.txt         # text layout trước correction
    text.txt        # bản nháp sau correction nếu có
    page.json       # source identity, box PDF/pixel, ứng viên và hash artifact
    READY.md        # ảnh + text + phần người dùng ghi review
```

Text Tesseract chưa ghép được với detector được giữ riêng trong
`parts[].unmatched_tesseract` và TXT/TSV; không tự trộn glyph rác thành câu hướng
dẫn. Text trong ảnh/ở lề màu giữ trong figure_candidates/margin_candidates. Không
coi việc tách ứng viên là đã xác định nội dung hình. Ảnh nguồn và raw vẫn có đủ.

Đường phân cách dọc mảnh giúp phát hiện ba cột Fadil; nền cảnh báo rộng không
được coi là đường chia cột. Bảng vẫn là candidate, đặc biệt các ô gộp/ký hiệu.
Sửa khoảng trắng chỉ khi hai bản đọc có bộ chữ/số giống hệt sau bỏ dấu; chỉ chèn
space, không đổi chữ, dấu, số, dấu câu, không tách bên trong chuỗi số/thập phân.
Còn có thể có lỗi OCR và thứ tự đọc trên layout chưa thử. Không bảo đảm hỗ trợ mọi
PDF hoặc OCR hoàn hảo chỉ vì module dùng chung.

```bash
python -m scripts.audit_ocr --source <PDF> --bundle <OUTPUT> --require-complete
```

Audit kiểm nguồn, run identity, checksum artifact, số trang, tọa độ và link review.
Không đo độ đúng chữ/số. Trạng thái complete_draft nghĩa là đã xử lý đủ trang,
không phải được người review duyệt.

## Correction không dùng chéo tài liệu

Không tự nạp file correction từ experiment Lux A. Chỉ áp dụng khi người chạy
chỉ định `--corrections`; bắt buộc khớp cả doc_id và SHA256 PDF. Định dạng riêng:

```json
{
  "schema_version": 1,
  "doc_id": "your-document-id",
  "source_sha256": "sha256-of-the-actual-pdf",
  "replacements": [
    {"pdf_page": 12, "old": "old exact text", "new": "source checked text",
     "expected_count": 1, "reason": "source page and region reviewed"}
  ]
}
```

Sai nguồn, sai trang hoặc số lần khớp sẽ báo lỗi, không tự áp dụng gần đúng. Format
legacy có whole_pages/parts của Lux experiment bị từ chối thay vì bỏ qua âm thầm.
Bộ review Lux A cũ và correction đã xác minh của nó vẫn được giữ nguyên.

## Nguồn model

- Tesseract best: https://github.com/tesseract-ocr/tessdata_best (vie/eng).
- RapidOCR 3.10.0 detector:
  https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx
- RapidOCR Latin recognizer:
  https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx

Tên file local phải khớp CLI. SHA thực tế và phiên bản package được ghi trong
config.json để audit; không dựa riêng vào tên model. Đây là PP-OCR thường,
không phải PaddleOCR-VL. Luồng tiếp theo là review dữ liệu và bàn giao theo contract
Nhóm 1; CLI này chưa tự tạo Document/chunk hay kích hoạt snapshot.
