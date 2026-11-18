# Chuẩn bị đầu vào ingest cho mọi workflow scrape

Nguồn sự thật: [prepare_ingest.py](../scripts/prepare_ingest.py),
[SourceEntry/Document](../scripts/scape/common/catalog.py),
[resolver](../scripts/scape/common/paths.py),
[policy nguồn](../src/domain/sources.py). Runtime contract 2.3 thêm loại `vehicle_profile`;
không tạo schema/bảng DB mới.

Khi bật `REVIEWED_OCR=1`, preparer dùng bản chữ/log trong Git cho ba PDF khớp
SHA đã đăng ký: Fadil, Lux A, Lux SA. Xem [Data Quickstart](DATA-QUICKSTART.md).
Các nguồn khác vẫn theo catalog, bộ lọc và cách nạp hiện có; không tự thay
chính sách nguồn để tích hợp OCR.

## 1. Nguồn canonical theo workflow

| Workflow | Manifest đầu vào | File được bàn giao | Cách ingest tiếp theo |
|---|---|---|---|
| Brochures | `manifest/brochures.yaml` | `raw/brochures/<doc_id>.pdf` | Document pipeline |
| Manuals PDF | `manifest/manuals.yaml` | `raw/manuals/pdf/<doc_id>.pdf` | Document pipeline |
| Manuals API | `manifest/manuals.yaml` | `processed/manuals/markdown/<doc_id>.md`; phản hồi nguồn trong `raw/manuals/api/` | Document pipeline |
| Warranty | `manifest/warranty_books.yaml` | `raw/warranty/<doc_id>.pdf` | Document pipeline |
| Sales | `manifest/sales_policies.yaml` | `raw/sale-policies/<doc_id>.pdf` | Document pipeline |
| Tài liệu khác/downloader | `manifest/sources.yaml` | Resolver theo format/doc_type; hiện có ERG VF 3 | Review phạm vi cứu hộ trước corpus khách hàng |
| Vinfastvn | `manifest/vinfastvn.yaml` | `processed/vinfastvn/<slug>/sections.md` | Ứng viên cần duyệt nguồn, tách khỏi corpus khách hàng |
| Locators | Raw JSON/JSON.GZ + sidecar provenance | `raw/vinfast_locators/`; chuẩn hóa ra JSONL | `scripts.ingest_locations`, không giả lập Document |

`sample.yaml` dành cho phát triển. `vf3-manual.yaml` và `vf6-manual.yaml` là tham chiếu
HTML lịch sử; nếu file cũ không có nhưng manual canonical tương ứng sẵn sàng, report
ghi `superseded` và doc_id thay thế. Không tự sao chép lại vào catalog chính.
Các mục FAQ, lịch bảo dưỡng, shop chỉ có catalog và chưa có collector được liệt kê riêng.

## 2. Contract và kiểm tra

- `SourceEntry` là metadata thu thập; checksum/ngày tải có thể null trước khi tải.
  `Document` là metadata đầy đủ, không chấp nhận trường thừa. Chuẩn bị không tự điền
  ngày hiệu lực bằng ngày crawl và không suy năm xe từ tên file.
- Cùng resolver được collector, preparer và `scripts.ingest` sử dụng. Ingest lấy PDF
  gốc từ raw hoặc nội dung đã ghép/trích từ processed; không lấy `sections.json`
  làm nội dung tài liệu và không ingest cả thư mục tùy ý.
- Checksum phải là SHA256 **của file ingest thực tế**. Hồ sơ xe giữ hash HTML trong
  sidecar/sections.json và hash Markdown trong manifest. Raw API và ảnh giữ provenance riêng.
- Policy HTTPS chung chấp nhận domain hãng/CDN/OM và bucket Google Cloud
  `vinfast-data-01` đã có trong catalog; nguồn phân phối không được coi là nguồn hãng.
  Collector và nhập structured facts dùng cùng policy này.
- Kiểm file không rỗng, metadata, checksum và khả năng đọc text. PDF dùng probe PyMuPDF
  chỉ đọc text; không chạy phát hiện bảng, OCR, VLM hoặc embedding. Không có text,
  hơn nửa số trang rỗng, hoặc trung vị dưới 30 từ/trang thì giữ để OCR/đối chiếu ảnh.
  Đây là ngưỡng sàng lọc; chưa phải kết luận chất lượng mọi bảng hay hình.
- Ngoại lệ OCR đã đăng ký đọc bản review và ghi `pinned_reviewed_ocr`, giữ
  trang vật lý, loại hai sơ đồ chưa đọc được. Không chạy engine lúc prepare;
  thiếu/sai hash báo lỗi thay vì fallback. Trạng thái đủ kỹ thuật không duyệt facts.
- Markdown/HTML sử dụng parser hiện có và validate Unicode/NUL/heading. Tên model
  được resolve theo `vehicles.yaml` trong manifest bàn giao; không đoán model/variant
  chưa có alias. Report giữ tên nguồn, tên canonical và cảnh báo chưa resolve.
- Khử trùng doc_id/checksum xuyên catalog trước khi xuất manifest; mọi nguồn vẫn có
  bản ghi trong report. Nguồn có checksum thay đổi không được gán lại doc_id cũ để vượt kiểm tra.

## 3. Trạng thái và điều kiện chọn

| Trạng thái | Ý nghĩa |
|---|---|
| `pending_acquisition` | Thiếu checksum/ngày tải |
| `missing_file` | Metadata có nhưng file local thiếu/rỗng |
| `checksum_mismatch` | Bytes local khác metadata |
| `needs_ocr` | Text PDF thiếu hoặc mật độ thấp; cần OCR/đối chiếu ảnh |
| `artifact_checksum_mismatch` | Markdown dựng lại khác hash đăng ký; chưa kết luận nội dung nghiệp vụ thay đổi, cần đối chiếu bản chờ review |
| `parse_error` / `unsupported_document_format` | Chưa đọc được bằng contract/parser hiện có |
| `duplicate` | Trùng định danh/checksum với nguồn khác |
| `superseded` | Tham chiếu legacy đã có manual canonical thay thế |
| `ready` | Qua kiểm kỹ thuật; vẫn phải xét phạm vi nguồn và nội dung |

`technical_ready` và `customer_ingest_ready` là hai điều kiện riêng. Preparer loại
vinfastvn, ERG dành cho nhân viên cứu hộ và sample khỏi manifest khách hàng theo phạm vi
hiện tại. `ready` chưa phê duyệt số liệu, thời hạn, PII, facts hoặc phát hành snapshot.
Nội dung PDF vẫn có thể cần kiểm ảnh/bảng dù có text; các cảnh báo được giữ trong report.

## 4. Gói bàn giao

Chạy từ `app/team-4.1/`:

```bash
.venv/bin/python -m scripts.prepare_ingest
# Kiểm lại nhưng không dựng lại hồ sơ xe:
.venv/bin/python -m scripts.prepare_ingest --no-rebuild-profiles
```

Preparer mặc định đọc HTML vinfastvn đã lưu và dựng lại Markdown/JSON theo parser mới,
giữ ngày thu thập từ provenance, không giả ngày tải mới. Các bản processed thay đổi
được sao lưu vào `processed/legacy/preparation/<run_id>/`. Nếu thiếu provenance khớp
hash HTML, giữ lỗi thay vì tự lấy ngày hiện tại. Collector cũng tự đăng ký các lần
crawl mới vào manifest ứng viên và ghi sidecar HTML.

```text
processed/ingest_ready/
├── documents.yaml           # Chỉ nguồn qua kiểm và thuộc phạm vi khách hàng
├── review_candidates.yaml   # Đọc được nhưng cần duyệt/phạm vi khác
├── plan.yaml                # argv cho bước tiếp theo; không tự chạy
├── report.json              # Mọi nguồn, metadata, trạng thái, warning, lineage
├── provenance.jsonl         # Từng nguồn, đường dẫn và checksum
├── REPORT.md                # Thống kê và danh sách đầy đủ
└── locators/<snapshot>/
    ├── normalized.jsonl
    └── rejected.jsonl
```

Exit code 1 nghĩa là còn nguồn canonical thiếu/không qua kiểm; các manifest subset
đã xuất vẫn hợp lệ và báo cáo ghi rõ nguồn chưa chọn. Lệnh không tải mạng, không gọi
LLM/embedding và không ghi DB. Chạy collector trước để tải file còn thiếu.

## 5. Bước sau khi xem báo cáo

`plan.yaml` chứa argv với interpreter, DATA_DIR/config và đường dẫn cụ thể đã chuẩn bị.
Document pipeline nhận `documents.yaml`; locator vẫn nhận raw + sidecar theo CLI riêng
và chỉ chọn snapshot mới nhất. Không dùng CSV lọc Hà Nội/TP.HCM để thay raw toàn quốc.

Chuẩn bị không tự chạy migration, ingest, `build_index`, import reviewed bundle hoặc
activate snapshot. Giá/thông số trong hồ sơ xe và nội dung chính sách chưa tự biến thành
`prices/specs/warranty_*`; cần bộ trích và đối chiếu nguồn/bundle đã duyệt ở bước nghiệp vụ.
