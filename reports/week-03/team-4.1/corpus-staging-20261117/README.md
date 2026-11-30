# Corpus thử chung cho handoff tuần 3

**Đã có [bản handoff mới ngày18/11](../corpus-handoff-20261118/README.md).**
Bản39 tài liệu ở đây giữ để đối chứng. Lux A trong bản này dùng `text.txt`
trước đối chiếu; bản mới chọn đúng transcript đã review và sửa thêm theo PDF.

Corpus ghép **3 HDSD OCR + 36 tài liệu native = 39 tài liệu** có sẵn,
checksum khớp manifest. Đây là staging để kiểm ingestion/retrieval và chuẩn bị
ablation; chưa phải corpus được duyệt để phát hành hoặc trích xuất dữ kiện.

- Bundle: `data/team-4.1/processed/corpus-trial/v1`, ID
  `corpus-trial-7c6634f02ad3`, config `1cccddb0`: **16.120 chunks**.
- 1.813 vị trí nguồn: 1.066 trang PDF và 747 section HTML/Markdown.
- Snapshot eval: `data/team-4.1/processed/corpus-trial/retrieval-v1`, ID
  `snap-20261110-1a27028d` (ngày trong ID do contract export lấy mốc nguồn).
- [Manifest chốt](manifest.json), [DB readback](db-checks.json),
  [snapshot readback](export-checks.json), [HTTP smoke](http-smoke.json),
  [câu kiểm tra](smoke-cases.json).

## Kiểm chứng

88 unit tests OCR/contract/review/parsing/corpus đạt; 4 integration tests
PostgreSQL/API đạt. Có kiểm HTML section riêng biệt, giữ đủ các mục con
Markdown, loại đầu vào sai checksum/ngoài phạm vi, export tương thích eval và
từ chối code chunker bị lệch. Ruff check và format check đạt.

Đã import và so toàn bộ nội dung chunk đọc lại PostgreSQL với bundle nguồn.
Nạp lại cùng bundle trả `duplicate` cho cả 39 tài liệu và vẫn đọc lại khớp
(xem [kết quả nạp lại](reimport-checks.json)).
HTTP thật đạt **13/13 vị trí kỳ vọng trong top5**; mọi chunk/provenance trả
về khớp bundle. Chín câu OCR cũ cộng bốn câu native được chọn theo nội dung
nguồn, có lọc `doc_id`. Đây là smoke wiring, không phải quality eval độc lập.

API thử: `http://127.0.0.1:18090`, schema `ocr_trial_corpus_v1`, container
riêng `team41-ocr-trial`. PostgreSQL container dùng tmpfs, dữ liệu thử có thể
mất khi dừng; dùng bundle để dựng lại. Không đổi DB/index phục vụ.

## Thay đổi code

- `scripts.prepare_corpus_trial`: đọc cả manifest HDSD từng mẫu xe; khử trùng
  theo checksum; ghi quyết định chọn/loại/thiếu cho từng đầu vào. Không tải thêm
  tài liệu hay sửa manifest. Chốt hash nguồn, metadata, parser và mã xử lý trong
  `input_identity`. Mọi chunk dùng cùng cấu hình, kể cả ba cuốn OCR.
- Giữ trích dẫn trang PDF vật lý; HTML/Markdown dùng `section_id`, không giả
  lập số trang. Các mục con Markdown chung H1 được giữ đủ nội dung dưới cùng
  mã nguồn. Che PII bằng `mask_text` hiện có cho cả corpus thử và corpus đo.
- `trial_store.load_bundle` nhận cả OCR và native; kiểm riêng danh tính từng
  section, không gộp các section HTML vì cùng có `pdf_page=null`.
- `scripts.export_corpus_trial`: xuất `snapshot.json` + `chunks.jsonl` theo
  contract retrieval/eval hiện có, đọc lại để so toàn bộ chunk; từ chối code
  chunker đã lệch hoặc thư mục output đã có dữ liệu.
- Smoke HTTP hỗ trợ kỳ vọng trang PDF hoặc evidence unit HTML/Markdown.

## Phạm vi đầu vào

36 tài liệu native: 15 HDSD HTML ô tô, 1 HDSD President PDF, 17 sổ bảo hành
PDF và 3 chính sách/dịch vụ Markdown. Giữ doc_id cũ để không tự đổi nhãn eval.
Nguồn native đã parse/chunk **chưa được review trực quan từng trang**.

- 4 đầu vào trùng checksum được khử trùng; 6 đầu vào ngoài phạm vi ô tô bị loại.
- 18 đầu vào còn thiếu file local được ghi rõ; không báo đã ingest toàn bộ
  tài liệu đăng ký trong manifest.
- 54 đầu vào được giữ ngoài: khuyến mãi chưa được Nhóm 2 xác minh hiệu lực,
  hồ sơ đại lý/giá/thông số đang thuộc Nhóm 2 và brochure không dùng cho specs.
  Không nạp hàng loạt văn bản khuyến mãi quá khứ.
- `model_year`, `trim`, `effective_date` không được suy từ tên file/catalog.
  Năm catalog giữ ở provenance để đối chiếu; không khẳng định phạm vi áp dụng.
- Dùng parser hiện có. PDF table extraction có thể chạy model layout ONNX
  local của PyMuPDF; không dùng LLM, VLM hoặc embedding API.

## Tái tạo và bàn giao

Chạy từ gốc repo, dùng phiên bản code đã commit và đúng dữ liệu local có hash
trong manifest. Đổi đầu vào/code tạo snapshot khác; chọn output mới khi tái chạy.

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.prepare_corpus_trial \
  --ocr-bundle data/team-4.1/processed/ocr-handoff/trial-v4 \
  --output data/team-4.1/processed/corpus-trial/v1

PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.export_corpus_trial \
  --bundle data/team-4.1/processed/corpus-trial/v1 \
  --output data/team-4.1/processed/corpus-trial/retrieval-v1
```

Nhóm 3 dùng thư mục `retrieval-v1` với loader eval hiện có; provenance chi tiết
vẫn ở `v1/provenance.jsonl`, liên kết bằng `chunk_id`. Chưa tạo dense embedding
hoặc chạy ablation/đo chất lượng. Smoke có lọc doc_id, không chứng minh router
chọn đúng xe hoặc chống rò dữ kiện.

Để dựng lại PostgreSQL/API, đặt `TEST_DATABASE_URL` cho DB local thử riêng
(xem [hướng dẫn staging OCR](../ocr-staging-20261117/README.md)), rồi chạy:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.ingest_ocr_trial \
  --bundle data/team-4.1/processed/corpus-trial/v1 \
  --schema ocr_trial_corpus_v1 --serve --port 18090
```

Nếu tiến trình ở cổng này đã chạy thì không mở thêm. Dữ liệu mới cần schema
mới. Kiểm HTTP bằng:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.smoke_ocr_trial_api \
  --base-url http://127.0.0.1:18090 \
  --bundle data/team-4.1/processed/corpus-trial/v1 \
  --cases reports/week-03/team-4.1/corpus-staging-20261117/smoke-cases.json \
  --output /tmp/corpus-api-smoke.json
```

## Việc vẫn còn trước khi chốt phần Huy

- Lux A vẫn chỉ review cấu trúc và một số mẫu; cần hoàn tất review nguồn.
  Loại Lux A107 và Lux SA218 do sơ đồ nguồn không đủ xác minh; giữ cảnh báo
  Fadil và mọi trạng thái chờ người duyệt. `facts_eligible=false` toàn bộ.
- Chưa nối vào registry/catalog DB của Nhóm 1 hoặc `/agent/chat`; tên mẫu xe
  giữa manifest cũ cần thống nhất theo catalog DB trước khi chốt bộ lọc xe.
- Chưa giải quyết mọi ảnh thiếu chú giải. Chưa có số đo coverage hình cho
  corpus ghép này. Không đồng nhất việc ingest text với tìm được mọi hình.
- Hiệu lực chính sách, giá/specs và bộ nhãn eval độc lập vẫn cần các nhóm phụ
  trách. Cần ablation trên đúng snapshot phục vụ trước nghiệm thu.

Các gói dữ liệu lớn ở `data/.../processed/` là artifact local, không nằm trong
Git; báo cáo chốt metadata/hash để kiểm tra và tái tạo, không thay thế việc
bàn giao artifact hoặc kho lưu trữ dùng chung giữa các thành viên.
