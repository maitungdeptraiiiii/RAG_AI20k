# OCR PDF dùng chung và bộ đối chiếu theo trang

**Dùng ba cuốn đã review trong ứng dụng bình thường:** bật `REVIEWED_OCR=1`
trong `.env`, rồi theo [Data Quickstart](DATA-QUICKSTART.md). Parser đọc text
và log từ `resources/ocr` trong app, không cần thư mục OCR local hoặc engine OCR.
Preparer/ingest/index/API dùng cùng config chunker. Revision OCR theo từng tài
liệu; bật/tắt OCR không thay hash chung hoặc buộc nạp lại tài liệu native.

Adapter chọn theo SHA PDF, nên upload đúng file dưới ID khác vẫn dùng bản chữ
đã review; metadata phải khai đúng mẫu xe và `doc_type=manual`. Không tự đoán
mẫu xe cho upload thiếu model. PDF thay bytes dưới ID đã đăng ký, sai mẫu xe,
sai loại hoặc bản chữ/log lệch hash đều bị chặn. PDF native chưa đăng ký vẫn
dùng parser thường; scan mới chưa có review không được tự coi là đã sẵn sàng.

PDF mới dùng các lệnh trong tài liệu này; bộ script pilot cố định cho Lux A
đã được bỏ sau khi có CLI dùng chung. Gói corpus hiện tại và lệnh bàn giao nằm ở
[handoff 2026-11-18](../../../reports/week-03/team-4.1/corpus-handoff-20261118/README.md).

## Kiểm tra OCR trong ứng dụng

Dùng backend/frontend chung theo [Quickstart](QUICKSTART.md), sau khi nạp data
với `REVIEWED_OCR=1` theo [Data Quickstart](DATA-QUICKSTART.md). Backend/chat OCR
thử riêng và proxy `OCR_API_TARGET` đã bỏ; không chạy thêm server cổng 18092.
Các báo cáo trial cũ giữ làm bằng chứng, không phải hướng dẫn vận hành hiện tại.

Câu thử: dung tích xy lanh Fadil (PDF 204), chiều dài cơ sở Lux A (PDF 94),
dung tích bình nhiên liệu Lux SA (PDF 191). Đối chiếu xe và trang trích dẫn.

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

## Quét chất lượng sau OCR

Chạy trên bundle đã hoàn tất; không cần chạy lại model OCR:

```bash
python -m scripts.review_ocr --source <PDF> --bundle <RAW_OUTPUT> \
  --output <NEW_REVIEW_OUTPUT> --corrections <SOURCE_CHECKED_JSON>
```

`--corrections` là tùy chọn, dùng đúng schema và SHA ở trên. Mỗi phiên bản code,
helper hoặc corrections mới cần thư mục output mới. Bản gốc không bị ghi đè.
Script tìm lại đường chia ba cột mảnh cạnh khung cảnh báo, đối chiếu số với lớp
chữ PDF tại cùng vị trí (từ chối ứng viên mâu thuẫn), rồi xuất từng trang và queue
nghi vấn. Không chọn số từ PP-OCR chỉ vì hai engine khác nhau.

`page.json` phân biệt `changes`, `resolved_issues` do correction nguồn và `issues`
chưa xử lý. `manifest.json` đếm trang được quét, không chứng nhận độ chính xác.
`visual_review=not_claimed_by_script`: không suy diễn đã xem ảnh từ việc script
chạy qua trang. Bảng so sánh hai engine cũng có thể bỏ sót lỗi cả hai cùng đọc sai,
lỗi tiếng Việt, ký hiệu trong hình, ô bảng và đơn vị. Trang không có issue vẫn cần
review trước khi lấy dữ kiện. Ảnh PDF và text từng trang nằm trong `READY.md`.

Đợt 2026-11-16: xem báo cáo `reports/week-03/team-4.1/ocr-review-20261116/`
ở gốc repository; corrections lưu trong Git, bundle ảnh/text giữ tại local.

Với đầu trang Fadil bị lẫn vào nội dung ba cột, thêm `--separate-running-head`.
Tùy chọn mặc định tắt; chỉ tách khi lớp chữ PDF có đúng một số trang ở mép
ngoài phía trên. Số trang và nhãn cùng hàng được giữ trong `running_head`
của `page.json` và dòng `[Đầu trang nguồn: ...]` trong text. Không suy số trang
từ thứ tự PDF; bỏ qua số giữa trang, cuối trang hoặc hai số trang mâu thuẫn.
Đây là chỉnh thứ tự đọc tự động, vẫn cần đối chiếu ảnh nguồn từng trang.

## Bàn giao OCR thành corpus thử nghiệm

Sau review, dùng `python -m scripts.prepare_ocr_handoff --lock <input-lock.json>
--output <NEW_OUTPUT>` từ môi trường app (hoặc đặt `PYTHONPATH=app/team-4.1` từ
gốc repo). Lệnh kiểm SHA PDF, từng trang và log review trước khi xuất documents,
pages, chunks, provenance và manifest. Giữ trang PDF vật lý; không suy đời xe
hay ngày hiệu lực từ tên file/catalog. Output này chỉ cho trial, không tự ghi DB.

Có thể kiểm BM25/trích dẫn bằng `python -m scripts.smoke_ocr_handoff --bundle
<OUTPUT> --cases <CASES_JSON> --output <RESULT_JSON>`. Xem cách chạy và các giới
hạn trong `reports/week-03/team-4.1/ocr-handoff-20261117/README.md` ở gốc repo.

## Tái lập bundle đánh giá trên PostgreSQL riêng

`python -m scripts.ingest_ocr_trial --bundle <TRIAL> --schema ocr_trial_<NAME>` dùng `TEST_DATABASE_URL` từ môi trường và chỉ chấp nhận
PostgreSQL local. Adapter kiểm gói trước khi ghi vào schema riêng, đọc lại
chunk và lưu provenance. Lệnh chỉ import offline, không khởi động API/chat phụ.
Không dùng PDF parser/OCR lại.
Xem báo cáo và lệnh chạy đầy đủ tại
`reports/week-03/team-4.1/ocr-staging-20261117/README.md` ở gốc repo.

## Ảnh minh họa từ PDF OCR

Cách mặc định đã chốt: bộ cắt vùng PDF cũ + bộ lọc chữ/cắt sát v12; không trích
bitmap rời. Ba cuốn Fadil/Lux A/Lux SA đã có crop plan theo SHA trong Git,
`ingest --skip-figures` tự lưu 615 PNG cùng thư mục/schema của ảnh PDF/HTML cũ.
Không cần chạy OCR hoặc model lại để tạo ảnh ba cuốn này trên máy mới.
Xem [Data Quickstart — Ảnh OCR lưu chung với ảnh PDF/HTML](DATA-QUICKSTART.md#ảnh-ocr-lưu-chung-với-ảnh-pdfhtml)
về đường lưu, metadata, đăng ký crop plan cho nguồn mới và giới hạn caption.

Bộ lọc `scripts.filter_pdf_crops` xuất `crop-plan.json` sau khi chọn vùng;
plan giữ cả bbox và khung render để không lệch mép do làm tròn pixel. Script
inventory `audit_corpus_images` trích từng bitmap thử nghiệm đã được bỏ.
