# Lux A2.0: thử OCR bảng, không dùng VLM

Thử riêng trang PDF 94 (trang sách 186–187); không phải extractor tổng quát.
Đầu vào là PNG 300 DPI hai nửa trang từ pilot, trong
`data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/`.

`gold.json` chứa 12 ô được trợ lý chép từ ảnh, tọa độ crop và nhãn để kiểm tra
OCR, chưa có reviewer độc lập. Tọa độ viết riêng cho hai trang này. Không dùng
các nhãn này làm bằng chứng extractor tự hiểu cấu trúc bảng/phiên bản xe.

Chạy từ root repo, khi Tesseract 5.3.4 và model vie+eng đã được giải nén:

```bash
LD_LIBRARY_PATH=/tmp/huy-luxa-ocr/root/usr/lib/x86_64-linux-gnu \
TESSDATA_PREFIX=/tmp/huy-luxa-ocr/root/usr/share/tesseract-ocr/5/tessdata \
OMP_THREAD_LIMIT=2 \
app/team-4.1/.venv/bin/python experiments/team-4.1/w03-ocr-luxa/run.py \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract
```

Hoặc dùng `--tesseract` trỏ executable cài sẵn và cấu hình tessdata tương ứng.
Không tự tải/cài dependency. Pillow có trong môi trường thử; chưa bổ sung dependency
production. `/tmp` có thể bị xóa; PNG/đầu ra processed không mặc định được commit.

Đầu ra `refined/`: ảnh crop, TXT, TSV, comparison.csv và results.json. CER là
Levenshtein tổng / tổng ký tự bản chép chuẩn sau NFC và gộp whitespace; giữ nguyên
hoa/thường, dấu câu, chữ số và dấu tiếng Việt. Exact-match tính theo cùng chuẩn hóa.
Không sửa output OCR bằng gold; không dùng whitelist số. Đây là tập phát triển nhỏ,
không phải đánh giá độc lập. CER của ô ngắn nhạy với lỗi riêng lẻ.

Kiểm `bbox` trong gold để khôi phục nguồn; tọa độ TSV ở crop đã thêm padding 24 px.
Đổi từ crop về half-page: cộng (bbox.x0-24, bbox.y0-24). Đổi sang PDF point:
nhân 72/300 rồi cộng nửa chiều rộng trang PDF nếu là bên phải. Giữ quy ước tọa độ
liên tục; pixel làm tròn khi render có thể gây sai số dưới một pixel.

## Nhận diện ô tự động và trang kiểm tra mới

`auto_tables.py` dò nét kẻ ngang/dọc trên raster 300 DPI; không dùng tọa độ
trong gold. Giữ nguyên threshold và PSM 13 trước khi chạy trang PDF 95:

```bash
LD_LIBRARY_PATH=/tmp/huy-luxa-ocr/root/usr/lib/x86_64-linux-gnu \
TESSDATA_PREFIX=/tmp/huy-luxa-ocr/root/usr/share/tesseract-ocr/5/tessdata \
OMP_THREAD_LIMIT=2 \
app/team-4.1/.venv/bin/python experiments/team-4.1/w03-ocr-luxa/auto_tables.py \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract --pages 94 95
```

Đầu ra ở pilot `auto/`: ảnh đánh số ô, ảnh crop, TXT/TSV và cells.json với bbox
trong hệ tọa độ nửa trang pixel và PDF point. Padding 24px, crop inset 4px:
TSV về half-page cộng (bbox.x0+4-24, bbox.y0+4-24). Có sai số làm tròn render.

`holdout-gold.json` là bản chép từ ảnh trang 188; dùng chỉ sau khi đóng băng
cấu hình, không làm đầu vào detector. Trang này đã được xem để chọn bảng, nên đây
là kiểm tra ngoài mẫu chỉnh cấu hình, không phải tập đánh giá mù hay benchmark.
Các phép so sánh dùng normalize/distance trong run.py. Chi tiết kết quả và giới hạn
ở báo cáo HUY-LUXA-OCR-PILOT-2026-11-16.md.

Giới hạn detector: chỉ dò khung chữ nhật có nét ngang dài; không xử lý đầy đủ ô
merge theo chiều dọc, bảng mất nét, bảng không viền hay xác định header/ngữ nghĩa.
Số candidate ở trang 94 chưa phải số ô đúng được review. PyMuPDF find_tables trên
môi trường hiện tại trả 0 bảng ở cả trang 94/95, nên spike dùng raster. Không thay
parser production. Dependency NumPy/Pillow dùng từ môi trường có sẵn.

## Làm sạch và so nhiều chế độ OCR

`refine_cells.py` đọc artifact auto/cells.json và ảnh crop, loại nét có độ phủ
trên 85% chiều crop, dò pixel chữ tối hơn 170, cắt sát nội dung rồi thêm padding.
Ô dưới 12 pixel tối được đánh dấu blank_candidate. Đây là heuristic cần kiểm trên
scan mờ; không chứng minh ô đó rỗng tuyệt đối. Không deskew hoặc xóa nét trong chữ.
Chạy cùng biến môi trường Tesseract như trên:

```bash
app/team-4.1/.venv/bin/python experiments/team-4.1/w03-ocr-luxa/refine_cells.py \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract --pages 95
```

Script OCR PSM 6/7/13, chọn confidence token trung bình có trọng số độ dài chữ;
không đọc gold khi nhận dạng. Phân loại text/numeric_or_code sau OCR để gắn cờ
review, chưa có classifier ảnh đủ tin cậy để chọn một engine trước OCR. Ô số/mã
luôn cần review; text bất đồng giữa mode hoặc confidence thấp cũng cần review.
Confidence không bảo đảm đúng: mã S5 có thể thành SS dù score cao.

Đầu ra auto/refined/results.json chứa tất cả ứng viên, lựa chọn và cờ review.
Gold trang 95 chỉ được đọc sau nhận dạng để tính điểm phát triển; hiện trang 95
là development, không tiếp tục gọi là holdout. Tên holdout-gold.json giữ để theo
lineage thử nghiệm ban đầu. Không sửa output OCR theo gold hoặc whitelist số.

Mapping TSV mới về half-page: cộng bbox ô + tight_bbox_in_body - 24px padding;
ảnh crop đầu vào đã inset 4px nên cộng thêm 4px. Metadata cleanup giữ tight bbox,
removed_rows và removed_columns. Blank candidate không có output TSV mới.

Runtime đã dùng: Python 3.12, Pillow 11.3.0, NumPy 2.4.6, PyMuPDF 2.1;
Tesseract 5.3.4, gói model vie/eng Ubuntu 4.1.0-2. Chưa đổi requirements app.

## OCR phần chữ và cảnh báo

`text_pilot.py` render 5 trang PDF (10 trang sách), so body PSM3 với hai cột
PSM3/PSM6; không tự chọn số đúng hoặc sửa theo gold. Chạy bằng cùng environment
LD_LIBRARY_PATH/TESSDATA_PREFIX/OMP_THREAD_LIMIT đã nêu:

```bash
app/team-4.1/.venv/bin/python experiments/team-4.1/w03-ocr-luxa/text_pilot.py \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract
```

`text_gold.json`: 10 câu chép từ ảnh trước OCR, gồm 5 cảnh báo và 5 hướng dẫn,
trên PDF 10/16/30/50/70. Đây là development, chưa review độc lập. Mỗi chế độ được
so bằng exact substring và minimum substring edit distance / số ký tự gold. Metric
không phạt chữ thừa ngoài đoạn; không đo completeness toàn trang, thứ tự đọc toàn
trang hoặc hallucination. So phân biệt hoa/thường, dấu và chữ số; không hợp thức
hóa 0/O. `matched_text` là đoạn được thuật toán căn chỉnh, có thể ngắn hơn text
thực tế do tie trong khoảng cách; kiểm TXT thô trước khi kết luận mất đầu câu.

Ảnh/TXT/TSV và results.json ở pilot `text/`. TSV bbox nhân 72/300 và cộng
bbox_pdf_points.x0/y0 từ runs để dẫn ngược về PDF. Các crop cố định có thể cắt
ảnh hoặc nội dung vượt cột; không sử dụng như bộ phân tích layout tổng quát.
Snapshot điểm số và căn chỉnh của lần chạy này: text-results-20261116.json.

Ứng viên columns_psm3 có substring CER 0,97%, exact 4/10; warnings exact 1/5.
Có lỗi 50 m thành 5O m; chưa chấp nhận phát hành corpus tự động. Cần mẫu được người
review, kiểm nội dung ngoài snippet và trang mới trước khi chạy full-book.

## Chạy nháp toàn bộ cuốn và review thủ công

`full_book.py` OCR toàn bộ 108 trang PDF Lux A2.0 bằng PSM3, gồm hai bản:
body từng nửa trang và hai cột từng nửa trang. Chạy 4 subprocess đồng thời,
mỗi process giới hạn một thread; PyMuPDF chỉ render trên main thread.

```bash
LD_LIBRARY_PATH=/tmp/huy-luxa-ocr/root/usr/lib/x86_64-linux-gnu \
TESSDATA_PREFIX=/tmp/huy-luxa-ocr/root/usr/share/tesseract-ocr/5/tessdata \
app/team-4.1/.venv/bin/python experiments/team-4.1/w03-ocr-luxa/full_book.py \
  --tesseract /tmp/huy-luxa-ocr/root/usr/bin/tesseract --workers 4
```

Đầu ra local `data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/full-book/`:

- REVIEW.md: mục lục từng trang và cờ cần kiểm; pages/pdf-NNN/REVIEW.md: ảnh gốc
  toàn trang 110 DPI, hai bản OCR và chỗ ghi nhận review của bạn.
- pages/pdf-NNN/source.png, native.txt: ảnh toàn trang và text gốc sẵn có trong PDF.
- Mỗi trang có 6 ảnh crop 300 DPI, 6 TXT, 6 TSV; columns.txt và body.txt là hai
  cách đọc để đối chiếu. Không ghép tự động hai bản rồi coi đó là đúng.
- page.json: bbox PDF, metadata/cấu hình và đầu ra từng lượt; config.json chặn dùng
  lại thư mục nếu cấu hình khác; manifest.json tổng kết; all-columns.txt gộp bản nháp.

Có checkpoint từng trang để tiếp tục sau lỗi; chỉ bỏ qua trang có đủ artifact trong
page.json, chưa kiểm checksum mỗi artifact. Trước khi resume phải giữ nguyên source,
engine/model và file output. Không xóa/ghi đè ghi chú review nếu trang đã có đủ output.
Nếu sửa OCR hay cấu hình, dùng thư mục output mới bằng cách đổi version đường dẫn
trong script; CLI hiện chưa có --output-dir. Không dùng script chạy lại trên file khác.

Tất cả trang khởi tạo unreviewed. Không gán số trang sách bằng công thức vì PDF có
bìa/trang ghép; xem số in trong ảnh. Cờ low_text (<30 từ trên một trang PDF) hoặc
độ dài body/columns chênh >max(30 từ,20%) chỉ để ưu tiên review, không đo độ đúng.
Toàn bộ là draft; xử lý đủ số trang không có nghĩa đã lấy đủ nội dung hay đúng số.
Bảng, số, đơn vị và cảnh báo cần kiểm thủ công; không ingest DB hay thay index.

TSV -> PDF: pixel nhân 72/300 và cộng x0/y0 của bbox_pdf_points tương ứng trong
page.json. Ảnh review toàn trang 110 DPI chỉ để xem; TSV thuộc crop 300 DPI.
Artifact lớn nằm trong processed, không commit. Commit chỉ code, tài liệu và bản
tổng kết nhỏ; máy khác cần có PDF nguồn, thư viện và Tesseract/model để chạy lại.

## Bản mới nhất để review: review-ready/READY.md

Bản `full-book/` trước đây là baseline; dùng **review-ready/READY.md** cho lượt review
mới. Chạy lại từ root repo theo thứ tự:

1. `layout_v2.py --tesseract <path> --best-data <tessdata_best> --fast-data <tessdata_cũ>`
2. `hybrid_book.py --models <thư_mục_model_PP-OCRv5>`
3. `prepare_review.py`
4. `audit_bundle.py`

Dùng interpreter venv app cho PyMuPDF; trong lần thử này các dependency OCR bổ sung
được cài riêng vào `/tmp/huy-rapidocr`, nên bước 2–3 có
`PYTHONPATH=/tmp/huy-rapidocr`. Tesseract chạy với LD_LIBRARY_PATH như các lệnh trên.
`requirements-ocr.txt` ghi phiên bản dependency đã dùng; không cài đè môi trường app.
Các model tải vào /tmp, không commit và không gửi PDF ra dịch vụ ngoài.

### Các lớp xử lý

- `layout_v2.py`: phân biệt trang đơn/trang đôi từ tỷ lệ hình học >2; để Tesseract
  nhận layout tự nhiên thay vì cắt hai cột cố định. Giữ best/fast TXT/TSV riêng và
  bbox từng vùng. Có lọc nhóm dấu chấm mục lục; đây vẫn là bước thử nghiệm, không
  dùng làm parser production.
- `hybrid_book.py`: PP-OCRv5 detection + Latin recognition chạy ONNX CPU; ghép với
  token tiếng Việt từ Tesseract best theo tọa độ. Giữ cả hai cách đọc và mọi mục
  thay theo engine số/mã. Không dùng gold khi nhận dạng, không dùng VLM/LLM để bịa
  chữ hoặc chuẩn hóa số. Confidence/cách ưu tiên engine không bảo đảm đúng tuyệt đối.
- `table_grid.py`: khôi phục nét bảng mảnh, giữ ranh giới ô; đọc vòng tròn rỗng/đặc
  từ pixel khi có đủ bằng chứng ký hiệu đơn lẻ. Không tự suy ý nghĩa mã, năm xe,
  phiên bản hoặc chính sách bảo dưỡng từ hình dạng ký hiệu.
- `prepare_review.py`: sửa thứ tự đọc đoạn một cột/hai cột trộn cùng trang, loại
  icon cảnh báo đỏ khỏi câu; giữ OCR trong hình riêng tại figure-candidates.json.
  Áp dụng correction có đối chiếu nguồn trong source_corrections.json, không sửa raw.
  Một số bảng ô gộp được trợ lý chép lại từ ảnh trong reviewed/. Các chú giải layout
  trong ngoặc vuông là bổ sung để đọc bảng, không phải trích nguyên văn nguồn.
- `audit_bundle.py`: kiểm đủ 108 trang, SHA256 PDF, bbox, TSV và link. Kiểm cả lỗi
  quote trong TSV đã từng khiến field text nuốt nhiều dòng; đọc TSV bằng QUOTE_NONE.
  Kiểm này không chứng minh độ chính xác OCR cả cuốn.

### Nguồn model và tái lập

Tesseract `tessdata_best` vie/eng lấy từ
https://github.com/tesseract-ocr/tessdata_best ; SHA256 thực tế trong layout-v2/config.json.
Model PP-OCR dùng bản model của RapidOCR 3.10.0:

- https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx
- https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx

SHA256 trong review-ready/config.json và snapshot đã commit. PP-OCRv5 là OCR
thông thường, không phải PaddleOCR-VL. Tài liệu model gốc:
https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.en.md

### Cách đọc và giới hạn

`pages/pdf-NNN/READY.md` là trang đối chiếu mới; `reviewed.txt` là text sau xử lý,
`text.txt`/page.json giữ kết quả trước các correction trực tiếp theo nguồn,
`review-log.json` giữ từng correction và actor. Raw Tesseract và JSON PP-OCR vẫn
được giữ. Script giữ lại phần ghi chú “Ghi nhận của bạn” khi tái tạo READY.md; không
sửa reviewed.txt bằng tay nếu định chạy lại, hãy ghi nhận vào phần notes.

16 đoạn mẫu sau xử lý/đối chiếu khớp hoàn toàn bản chép của trợ lý; đây **không phải
100% OCR accuracy**, không phải đánh giá độc lập, không thay thế review toàn cuốn.
Trước correction theo nguồn: mẫu cũ 9/10 exact (substring CER 0,24%), mẫu thêm 4/6
exact (0,50%; hai lỗi là icon lẫn vào câu). Các chữ trong hình/sơ đồ quá nhỏ giữ riêng,
đặc biệt PDF107 phải: ảnh nhúng chỉ 131–133 × 154–189 pixel mỗi mảnh, không suy nhãn
cầu chì từ OCR rác. Các bảng mã/ô gộp còn cần người review trước khi dùng làm facts.

Code hỗ trợ checkpoint; bundle raw/ảnh lớn không nằm trong Git. Không đổi nguồn,
model, config hoặc sửa raw trong cùng output. SHA model được giữ để tránh nhầm
cấu hình; thay thuật toán nên dùng output version mới. Không ingest DB/index.

## Quét toàn cuốn sau review lần 2

Sau `prepare_review.py`, chạy `sweep_review.py`, rồi `render_sweep_proofs.py` và
`audit_bundle.py`. Bộ quét đọc tất cả 108 trang, không tự sửa theo regex/engine.
SWEEP.md/sweep.json trong bundle là danh sách chỉ báo, không phải danh sách lỗi
đã xác nhận. Chỉ báo “unusual_latin_token” có thể là tên hãng hoặc nhãn UI đúng.
Các báo nhầm số do engine đối chứng đọc “ở” thành 8 được giữ nguyên sau nhìn nguồn.

`sweep_decisions.json` giữ 64 mục mức cao đã xem ảnh crop từ PDF gốc, gồm 34 mục
sửa, 3 mục được phủ bởi bản chép phần bảng/hướng dẫn và 27 mục giữ nguyên theo
nguồn. ID và bbox ổn định để dựng lại 4 sheet ảnh; không gán ID mới theo danh sách
sau sửa. Các sửa bổ sung về thứ tự bước, cảnh báo và bảng được ghi trực tiếp trong
source_corrections.json với lý do. File trong reviewed/ là bản chép nguồn có chọn
lọc, không phải output thuần của engine và không phải nhãn benchmark độc lập.

`layout_repair.py` kiểm tọa độ token TSV để tách box OCR ghép nhầm hai cột văn bản;
chỉ áp dụng khi vùng có đủ bằng chứng hai cột và khoảng trắng giữa cột, không tách
mù dòng có số hay các ô bảng. Một ví dụ đã kiểm là PDF3. Việc phân loại mục lục dựa
trên các box số trang riêng, thay vì mặc định mọi vùng natural_rows là mục lục.

Các regression source đã kiểm gồm 32°C (PDF55), nút 3 / 97.5 (PDF101), LL01 5W-30
(PDF78), danh sách đồng hồ (PDF35), bảng áp suất (PDF72), 8 dụng cụ (PDF84) và bố
cục hai cột PDF3. Mọi kiểm tra đều chạy trên bundle cuối. Không còn chỉ báo mức cao
chưa xử lý trong bộ quy tắc quét hiện tại; điều này **không có nghĩa OCR hoàn hảo**
hoặc đã kiểm từng ký tự cả cuốn. Ảnh cầu chì quá nhỏ vẫn giữ trạng thái chưa xác minh.
