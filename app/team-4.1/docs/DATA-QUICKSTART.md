# Data Quickstart: tải đủ dữ liệu và nạp DB trên máy mới

[Quickstart môi trường](QUICKSTART.md) · [Chuẩn bị ingest](INGEST-PREPARATION.md) · [Ingestion](INGESTION.md) · [Địa điểm](LOCATIONS.md)

`raw/` và `processed/` không commit. Máy mới chỉ có `data/team-4.1/manifest/`; mọi file
nội dung phải tải lại bằng collector rồi mới ingest. Mọi lệnh chạy từ `app/team-4.1/`.

**Bổ sung OCR:** Fadil/Lux A/Lux SA có bản chữ đã review trong Git. Bật
`REVIEWED_OCR=1` để ba PDF này đi qua cùng prepare/ingest/index/API như tài liệu
khác. Các manifest, cách chọn nguồn và lệnh cho nhóm data còn lại giữ nguyên.

## 1. Nguồn dữ liệu

Danh sách tài liệu cụ thể (doc_id, URL, checksum) nằm trong manifest; bảng dưới mô tả nguồn
gốc và cách xử lý từng nhóm, không phụ thuộc dữ liệu đang có trên máy nào.

| # | Nhóm | Nguồn gốc | `doc_type` | Manifest | Lệnh thu thập | File sau khi tải | Xử lý khi ingest |
|---|---|---|---|---|---|---|---|
| 1a | HDSD dạng PDF | PDF trên om.vinfastauto.com, cho xe không có bản HTML | `manual` | `manuals.yaml` (mục `format: pdf`); President dùng `president-manual.yaml` | `scrape manuals collect --kind pdf` | `raw/manuals/pdf/<doc_id>.pdf` | `StructuredPDFParser`, chunker `structured`; `--skip-figures`: không gọi VLM, hình lưu PNG + trang + bbox + chú giải đọc bằng code vào bảng `figures`, không tạo chunk, không embed |
| 1b | HDSD dạng HTML | API om.vinfastauto.com, mỗi xe một manifest riêng | `manual` | `<xe>-manual.yaml` (15 xe, trừ `president-manual.yaml` là PDF) | `scripts.fetch_om` | `processed/manuals/html/<doc_id>.html` + `<doc_id>/images/` | `OmHtmlParser`, chunker `structured`; chunk theo mục `om-<id>`; hình lưu kèm chú giải đọc bằng code |
| 2 | Sổ bảo hành | PDF trên static-cms-prod.vinfastauto.com, theo từng xe | `warranty_policy` | `warranty_books.yaml` | `scrape warranty collect` | `raw/warranty/<doc_id>.pdf` | PDF parser, `model` theo từng xe |
| 3 | Bảng giá | Trang xe trên vinfastvn.vn (danh sách xe lấy từ API sản phẩm) | `vehicle_profile` | `vinfastvn.yaml` (scraper tự cập nhật) | `scrape vinfastvn` | `processed/vinfastvn/<slug>/sections.json` + `sections.md` | `ingest_tool_data --vinfastvn`: ghi thẳng `vehicle_versions` + `prices`, không qua duyệt; chỉ giá niêm yết, bỏ giá ưu đãi; `valid_from` = ngày trang cập nhật |
| 4 | Showroom, xưởng dịch vụ, trạm sạc | File locator toàn quốc trên CDN VinFast | (bảng `locations`) | sidecar `*.meta.json` | `scrape locators` | `raw/vinfast_locators/vinfast-locators-<n>.json` + `.meta.json` | `scripts.ingest_locations`, không đi qua document pipeline |
| 5 | Chính sách bảo hành chung | vinfastauto.com/vn_vi/chinh-sach-bao-hanh-oto | `warranty_policy`, `model: null` | `shared-policies.yaml` | Tải từ Google Drive (trang chặn bot, bản lưu tay) | `raw/vinfast-warranty-policy-vi.md` | Parser markdown. Câu hỏi về xe cụ thể ưu tiên sổ bảo hành của xe |
| 6 | Chính sách bảo dưỡng | vinfastauto.com/vn_vi/dich-vu-bao-duong-oto | `service_policy`, `model: null` | `shared-policies.yaml` | Tải từ Google Drive | `raw/vinfast-maintenance-service-vi.md` | Parser markdown |
| 7 | Chính sách sửa chữa | vinfastauto.com/vn_vi/dich-vu-sua-chua-oto | `service_policy`, `model: null` | `shared-policies.yaml` | Tải từ Google Drive | `raw/vinfast-repair-service-vi.md` | Parser markdown. Không có số ngày cam kết và giá, không suy đoán |

Ngoài phạm vi corpus khách hàng: brochure (`brochures.yaml`), ERG cứu hộ (`sources.yaml`,
dành cho nhân viên cứu hộ).

## 2. Cài môi trường

Cần Python 3.11+, Docker (Docker Desktop trên Windows/macOS), git và OpenRouter API key.

**2.1. Cài thư viện**

```bash
cd app/team-4.1
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

**2.2. Tạo `.env`**

```bash
cp .env.example .env                   # Windows: copy .env.example .env
```

Sửa trong `.env`:

| Biến | Giá trị |
|---|---|
| `DATABASE_URL` | Comment dòng Supabase, bỏ comment dòng local `postgresql+psycopg://carassist:carassist@localhost:5432/carassist` |
| `OPENROUTER_API_KEY` | Key ở openrouter.ai/keys (dùng cho `build_index`) |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_BASE_URL` | Giữ mặc định (`openai/text-embedding-3-small`, `1536`) |
| `DATA_DIR`, `CONFIG_PATH` | Giữ mặc định (`../../data/team-4.1`, `configs/base.yaml`) |
| `REVIEWED_OCR` | `1` để đọc bản chữ OCR đã review theo SHA PDF nguồn |
| `CHUNK_CONFIG_HASH` | Để trống khi dựng bộ mới; không ghim index cũ khi nạp OCR mới |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` | Chỉ cần cho `ask --answer`/agent; ingest dùng `--skip-figures` nên không gọi VLM |

Nếu đã có `.env`, chỉ thêm `REVIEWED_OCR=1`, không copy đè key. Biến này chỉ
chọn parser khi ingest, **không đổi hash chunker chung**; API và tool data đọc
cùng config dù bật/tắt OCR. CLI hỗ trợ `--reviewed-ocr` / `--no-reviewed-ocr`
để ghi đè `.env` cho lượt nạp. Revision OCR lưu theo từng tài liệu/config trong
`document_processing`; đổi transcript/parser chỉ thay chunk và vector của tài
liệu đó trong transaction. Cần `alembic upgrade head` trước khi nạp OCR.

Nếu đã nạp bằng profile OCR toàn corpus cũ (`6d665ec8`), bỏ ghim
`CHUNK_CONFIG_HASH` cũ, nạp lại theo mục 5 và chạy `build_index`, rồi restart
backend. Đây là chuyển đổi một lần từ lỗi profile cũ; các snapshot cũ không
được tự gắn nhãn thành config mới. Từ bản sửa này, bật OCR không làm đổi config
native. Chỉnh sửa nội dung OCR đã chốt vẫn cần ingest lại tài liệu bị đổi và
build_index để tạo lại vector đã bị invalidation.

**2.3. Bật Postgres + pgvector**

```bash
docker compose up -d                   # chạy lại mỗi lần bật máy
docker compose ps                      # cột STATUS phải là "healthy"
```

**2.4. Chạy migration**

```bash
python -m alembic upgrade head
python -m alembic current              # phải in revision kèm "(head)"
```

Migration tạo đủ bảng: `documents`, `chunks`, `chunk_embeddings`, `figures`, `icons`,
`locations`, bảng tool (`vehicle_versions`, `prices`, `specs`, `warranty_*`, `maintenance_items`,
`fee_rules`) và `snapshots`. Chạy lại không tạo trùng. Không trỏ `DATABASE_URL` sang Supabase
pooler khi chạy test integration (pooler bỏ qua `search_path`, test sẽ xóa bảng thật).

**2.5. Kiểm tra cài đặt**

```bash
ruff check . && python -m pytest tests/unit -q   # không cần DB
```

## 3. Tải dữ liệu

Các lệnh có thể chạy lại; file đã có và đúng checksum được giữ nguyên.

```bash
source .venv/bin/activate

# 1a. Hướng dẫn sử dụng PDF
python -m scripts.scrape manuals collect --kind pdf
# President: tải theo president-manual.yaml (doc_id vinfast-president-2020-manual-vi, khớp eval)
python -m scripts.download_sources --manifest ../../data/team-4.1/manifest/president-manual.yaml

# 1b. Hướng dẫn sử dụng HTML: xe | năm | chapter (id một mục bất kỳ, tham số lv2 trên URL) | doc_id
while IFS='|' read car ver chapter doc; do
  python -m scripts.fetch_om --car "$car" --version "$ver" --chapter "$chapter" --doc-id "$doc"
done <<'LIST'
VF2|2026|1316729|vinfast-vf2-2026-manual-vi
VF3|2026|1272216|vinfast-vf3-2026-manual-vi
VF5|2026|1366864|vinfast-vf5-2026-manual-vi
VF6|2026|1341368|vinfast-vf6-2026-manual-vi
VF7|2026|1345298|vinfast-vf7-2026-manual-vi
VF8|2026|1375657|vinfast-vf8-2026-manual-vi
VF9|2026|1372699|vinfast-vf9-2026-manual-vi
VF e34|2024|1325184|vinfast-vf-e34-2024-manual-vi
VF MPV 7|2026|1369506|vinfast-vf-mpv7-2026-manual-vi
LacHong900LX|2026|1326624|vinfast-lac-hong-900lx-2026-manual-vi
Limo Green|2026|1369293|vinfast-limo-green-2026-manual-vi
Minio Green|2026|1271250|vinfast-minio-green-2026-manual-vi
Herio Green|2026|1275999|vinfast-herio-green-2026-manual-vi
Nerio Green|2026|1323824|vinfast-nerio-green-2026-manual-vi
EC VAN|2026|1338855|vinfast-ec-van-2026-manual-vi
LIST

# 2. Sổ bảo hành
python -m scripts.scrape warranty collect

# 3. Bảng giá (trang xe vinfastvn.vn)
python -m scripts.scrape vinfastvn

# 4. Showroom, xưởng dịch vụ, trạm sạc
python -m scripts.scrape locators

# Bộ phụ (tùy chọn)
python -m scripts.scrape brochures
```

Tài liệu chung (dòng 5–7): vinfastauto.com chặn bot nên tải bản lưu tay từ Google Drive.
`ingest` kiểm checksum theo `shared-policies.yaml`; file trên Drive bị sửa thì ingest dừng.

```bash
python - <<'EOF'
import urllib.request
from pathlib import Path

raw = Path("../../data/team-4.1/raw")
raw.mkdir(parents=True, exist_ok=True)
files = {
    "vinfast-warranty-policy-vi": "19-LZLjZF5iTnqmXKiykJg5fMG3_lwBTO",
    "vinfast-maintenance-service-vi": "11ssmiLQM2PQ6RVkyck5KKpOAQGUQId2O",
    "vinfast-repair-service-vi": "1L2sxIGitn91dKHbp2K5p3MXMdOIDvPK7",
}
for doc_id, drive_id in files.items():
    url = f"https://drive.google.com/uc?export=download&id={drive_id}"
    data = urllib.request.urlopen(url, timeout=60).read()
    (raw / f"{doc_id}.md").write_bytes(data)
    print(doc_id, len(data), "bytes")
EOF
```

## 4. Kiểm tra trước khi nạp

```bash
python -m scripts.prepare_ingest
```

Đọc `data/team-4.1/processed/ingest_ready/REPORT.md`. Lệnh này không ghi DB, không gọi mạng.
Exit code 1 nghĩa là còn nguồn chưa qua kiểm; các mục `ready` vẫn được đưa vào
`documents.yaml`. Xử lý theo trạng thái:

| Trạng thái | Việc cần làm |
|---|---|
| `missing_file` | Chạy lại collector của nhóm đó |
| `checksum_mismatch` / `source_changed` | Nguồn đã đổi; báo owner cập nhật manifest, không sửa checksum tay |
| `needs_ocr` | Scan chưa có bản review được đăng ký; làm OCR/review theo [OCR.md](OCR.md). Ba cuốn đã đăng ký sẽ `ready` khi bật `REVIEWED_OCR=1` |
| `duplicate` | Bình thường nếu cùng file với mục khác (vd. President trong `manuals.yaml`) |

### OCR trên máy mới

Sau khi tải PDF bằng collector ở mục 3, không cần chép `processed/ocr` hoặc ZIP
của Huy, không cần chạy model OCR lại cho ba cuốn đã review. Adapter dùng
[runtime manifest](../resources/ocr/documents.json)
và 540 bản chữ/log trong `app/team-4.1/resources/ocr`, kiểm SHA nguồn và từng trang trước khi nạp.
Ảnh dùng [crop plan v12](../resources/ocr/crops.json)
đã chốt trong Git: bộ cắt PDF cũ + lọc chữ OCR, cắt sát hình; không lấy từng
bitmap rời trong PDF. Plan chứa tọa độ theo đúng SHA PDF, không phụ thuộc
`processed/ocr` hay các thư mục `image-spike` trên máy Huy.
Report ghi `parse_check=pinned_reviewed_ocr`; thiếu/sai hash thì báo lỗi, không
âm thầm lấy lại lớp chữ PDF gốc.

Người khác **không phải review lại ba cuốn này mỗi lần nạp**. Kiểm checksum,
đọc bản chữ và ingest chạy local, không gọi LLM/VLM và không tốn token review.
Chỉ cần xử lý lại phần liên quan khi PDF hoặc bản chữ/lock thay đổi. Quy trình
này áp dụng cho ba cuốn đã đăng ký, không tự duyệt PDF scan mới.

Số trang PDF được giữ nguyên. Lux A PDF107 và Lux SA PDF218 không sinh chunk;
ba cuốn OCR không tự sinh caption/VLM từ sơ đồ chưa xác minh. Năm/phiên bản/
hiệu lực vẫn theo metadata đã đăng ký, không được xác minh bằng OCR. `ready`
là điều kiện kỹ thuật, không phải duyệt structured facts.

`.gitattributes` giữ LF cho các file khóa SHA khi checkout trên Windows.
### Ảnh OCR lưu chung với ảnh PDF/HTML

Không cần lệnh cắt ảnh riêng cho ba cuốn đã chốt. Các lệnh `ingest --skip-figures`
ở mục 5 tự tạo/tái sử dụng **615 PNG** (Fadil 237, Lux A 187, Lux SA 191), rồi
upsert metadata vào bảng `figures`, kể cả khi tài liệu được báo `duplicate`.
`--skip-figures` ở đây nghĩa là không gọi VLM; vẫn lưu ảnh.

```text
$DATA_DIR/processed/figures/<doc_id>/fig-<trang PDF>-<thứ tự>.png
```

Ví dụ: `data/team-4.1/processed/figures/fadil-2019-caec6dfd/fig-024-02.png`.
Đây là cùng thư mục `processed/figures/<doc_id>/` và schema `Figure` đang dùng
cho vài nghìn ảnh cũ: `image_path` tương đối với `processed`, kèm doc_id,
trang/bbox và SHA256. PDF OCR lưu PNG; HTML vẫn giữ định dạng ảnh nguồn và tên
mục như trước. Không đổi bộ cắt PDF native, HTML hoặc các ảnh cũ của chúng.
Nếu xóa PNG OCR, ingest lại sẽ render lại từ PDF nguồn; không chạy OCR lại.

Ảnh OCR giữ `draft`, không tự ghép chú giải/callout hoặc sinh chunk ảnh để tìm
kiếm. Nội dung chữ vẫn dùng các chunk OCR đã chốt. Hình sơ đồ từng bị loại
khỏi retrieval chỉ là asset tham khảo, không được tái đưa số liệu chưa xác minh
vào câu trả lời qua bước lưu ảnh này. Không gọi LLM/VLM, không tốn token cho cắt ảnh.

Với PDF scan **mới hoặc đổi nội dung**, chạy OCR theo [OCR.md](OCR.md), tạo vùng
cắt bằng bộ cắt cũ (`scripts.audit_pdf_captions --ocr-only`) rồi lọc bằng
`scripts.filter_pdf_crops` với geometry OCR tương ứng. Bộ lọc xuất
`crop-plan.json`; đăng ký vùng đã chốt theo SHA PDF vào `resources/ocr/crops.json` và cập
nhật checksum trong `src/ingestion/ocr/figure_assets.py`. Không sao chép tọa độ
của xe khác sang PDF mới. Đây là bước đăng ký nguồn mới, không phải review lại
ba cuốn hiện tại. Thiếu/sai plan thì ingest dừng, không quay lại trích bitmap rời.
Cách trích bitmap thử nghiệm `scripts.audit_corpus_images` đã bỏ.

Tài liệu native/HTML/Markdown còn lại tiếp tục dùng các lệnh và quy tắc cũ
bên dưới; tích hợp OCR không tự thêm/bỏ nguồn, đổi alias hoặc loại tài liệu.

## 5. Nạp vào database

Mọi lệnh `ingest` chạy với `--skip-figures`: không gọi VLM, giữ nguyên `chunk_config_hash`
(không sửa `ingestion.figures` trong `configs/base.yaml`). Hình được lưu kèm chú giải đọc bằng
code cho PDF/HTML native; agent trích "số N trên hình pXXX-YY" và code kiểm số đó
có trong chú giải. Riêng OCR dùng crop plan ở trên, lưu ảnh không tự ghép chú giải.

```bash
D=../../data/team-4.1/processed/ingest_ready

# Tài liệu: HDSD, sổ bảo hành
python -m scripts.ingest --manifest $D/documents.yaml --skip-figures
# HDSD HTML: preparer không đưa manifest HTML vào documents.yaml; ingest trực tiếp từng xe
# president-manual.yaml đã vào documents.yaml qua prepare_ingest nên bỏ qua ở đây
for f in ../../data/team-4.1/manifest/*-manual.yaml; do
  [ "$(basename "$f")" = president-manual.yaml ] && continue
  python -m scripts.ingest --manifest "$f" --skip-figures
done
# Tài liệu chung: bảo hành, bảo dưỡng, sửa chữa
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/shared-policies.yaml --skip-figures
# Trang giá vinfastvn: cần có trong documents + chunks thì snapshot tool mới nhận
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/vinfastvn.yaml --skip-figures
python -m scripts.build_index

# Showroom/xưởng/trạm sạc (lấy file locator mới nhất)
python -m scripts.ingest_locations --input "$(ls -t ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-*.json | grep -v '\.meta\.json$' | head -1)"

# Đăng ký tài liệu cho tool, tạo và kích hoạt snapshot
python -m scripts.ingest_tool_data --manifest $D/documents.yaml --reviewed-by <tên>
python -m scripts.ingest_tool_data \
    --manifest ../../data/team-4.1/manifest/shared-policies.yaml --reviewed-by <tên>
for f in ../../data/team-4.1/manifest/*-manual.yaml; do
  [ "$(basename "$f")" = president-manual.yaml ] && continue
  python -m scripts.ingest_tool_data --manifest "$f" --reviewed-by <tên>
done

# Bảng dữ kiện cho tool (giá vinfastvn, thông số HDSD, phí lăn bánh): một lệnh, chạy lại được
python -m scripts.sync_tool_data
```

Mẫu xe chưa resolve hoặc thiếu `sections.json` bị bỏ qua, có cảnh báo.

**Đồng bộ dữ liệu giữa các máy.** DB không lên git; mỗi người chạy Postgres local. Thứ được
commit là nguồn để dựng lại DB: manifest, chỉnh tay thông số (`reviewed/specs/fixes.yaml`) và
bundle phí đã duyệt (`reviewed/fees/`). File sinh ra hoặc tải về không commit: PDF văn bản phí
(`raw/fees/`), bundle thông số (`raw/specs/`), `processed/`. Sau khi pull, chạy lại
`python -m scripts.sync_tool_data` là có cùng bảng dữ kiện. Lệnh này:

1. đăng ký văn bản thuế phí (`manifest/fee_regulations.yaml`) vào `documents` mà không chunk,
   vì phí chỉ dùng cho tool tính giá, không vào RAG; cần file `raw/fees/<doc_id>.pdf` đúng checksum;
2. nạp giá/phiên bản/màu/khuyến mại từ trang vinfastvn;
3. sinh bundle thông số từ HDSD HTML + `fixes.yaml` vào `raw/specs/` (`extract_specs`, cập nhật
   `reviewed/specs/REPORT.md`) rồi nạp, cùng bundle phí trong `reviewed/fees/` (bỏ bundle
   `reviewed_by: chua-duyet`);
4. tạo snapshot theo chunk config của snapshot đang active (không cần ingest lại corpus) rồi
   kích hoạt; `--no-activate` chỉ tạo candidate.

Điều kiện trên máy chạy (lệnh dừng và báo rõ nếu thiếu):

- `alembic upgrade head` đã chạy (cần migration `0014_fee_inspection_certificate`).
- Trang vinfastvn và HDSD HTML đã ingest (mục trên), nên có `processed/manuals/html/*.html`.
  Bundle thông số chỉ nhận khi checksum HDSD trong `documents` khớp manifest; snapshot cần chunk
  của chúng theo chunk config đang phục vụ.
- `processed/vinfastvn/*/sections.json` có sẵn (`python -m scripts.scrape vinfastvn`).
- PDF văn bản phí: tự tải khi thiếu, trừ QĐ 1838 trên `moc.gov.vn` (máy chủ thiếu chứng chỉ
  trung gian): tải bằng trình duyệt từ URL trong `manifest/fee_regulations.yaml` vào
  `raw/fees/vn-qd-1838-2026-gia-kiem-dinh.pdf`. Mạng công ty có proxy chặn HTTPS thì đổi mạng.

Kiểm tra sau khi chạy (không tốn lượt LLM):

```bash
python -m scripts.run_tool estimate_on_road_cost --args '{"model": "VF 8",
  "line": "VF 8", "version": "Vinfast VF 8 Eco (Pin CATL)", "color_group": "basic",
  "province": "Hà Nội"}'                       # complete: true, 6 khoản phí, có VAT
python -m scripts.run_tool get_vehicle_info --args '{"vehicles": [{"model": "VF 8", "line": "VF 8"}],
  "include": ["prices", "specs"], "attributes": ["length", "curb_weight"]}'
```

Thông số: sửa `reviewed/specs/fixes.yaml` (tách ô nhiều giá trị, gán `version_key`), xem trước
bằng `python -m scripts.extract_specs` (ghi `raw/specs/` và `REPORT.md`), rồi chạy
`sync_tool_data`. Phí: nguồn và quyết định trong `reviewed/fees/SOURCES.md`.
Snapshot gồm mọi batch trong DB; batch nào có mẫu xe ngoài `vehicles.yaml` sẽ làm lệnh dừng.

Lệnh chính xác (đường dẫn tuyệt đối, config) có trong `$D/plan.yaml`.
`build_index` phải chạy sau mỗi lần `ingest`.

Chi phí embedding tách khỏi review OCR: lần đầu hoặc khi đổi model/config cần
tạo vector mới. Chunk đã có vector cùng model/config và nội dung được giữ lại,
không gọi API embedding lại. Chat sinh câu trả lời vẫn dùng token LLM bình thường.

## 6. Kiểm tra

```bash
python -m scripts.ask "Sổ bảo hành VF 6 bảo hành pin bao lâu?"
python -m scripts.ask "Hướng dẫn sạc VF 3"
python -m scripts.ask "Dung tích xy lanh Fadil 1399"
python -m scripts.ask "Chiều dài cơ sở LUX A2.0"
python -m scripts.ask "Dung tích bình nhiên liệu LUX SA 2.0"
```

Mỗi câu phải trả về chunk đúng xe/loại tài liệu, có số trang hoặc mục.

## 7. Giới hạn hiện tại

| Giới hạn (theo code) | Ảnh hưởng | Cách xử lý |
|---|---|---|
| `prepare_ingest` chỉ biết `vf3-manual.yaml`, `vf6-manual.yaml` (khai cứng trong `SUPPLEMENTAL`) và luôn loại chúng khỏi `documents.yaml` | HDSD HTML không đi qua preparer; manifest HTML của xe khác không được preparer kiểm | Ingest trực tiếp từng `<xe>-manual.yaml` như mục 5; xe mới cần chapter id (`lv2` trên URL), chạy `fetch_om`, tạo manifest với checksum file HTML |
| Preparer vẫn đọc các mục `format: markdown` trong `manuals.yaml` | Không chạy `manuals collect --kind html` thì các mục này báo `missing_file`; nếu có file thì chúng vào `documents.yaml` | Không chạy `--kind html`; bỏ qua cảnh báo `missing_file` của các mục này |
| PDF chưa đăng ký review có trung vị dưới 30 từ/trang hoặc quá nửa trang rỗng | Tài liệu đó vẫn bị gắn `needs_ocr` | Ba PDF đã review dùng `REVIEWED_OCR=1`; scan mới cần OCR/review riêng |
| Nguồn vinfastvn.vn bị preparer gắn `non_official_source` | Trang giá không có trong `documents.yaml` | Ingest trực tiếp `vinfastvn.yaml` như mục 5; `ingest_tool_data` chấp nhận vinfastvn.vn cho giá |
| `ingest` dừng khi checksum file khác manifest | `fetch_om` tải lại hoặc file Drive đổi nội dung thì không ingest được | Đăng ký phiên bản mới trong manifest, không sửa checksum tay. Riêng `scrape vinfastvn` tự ghi checksum mới vào `vinfastvn.yaml` |
| `documents.checksum_sha256` là UNIQUE; `president-manual.yaml` và mục President trong `manuals.yaml` cùng một PDF | Chỉ ingest được một doc_id | `prepare_ingest` đọc `president-manual.yaml` trước `manuals.yaml`: giữ `vinfast-president-2020-manual-vi` (khớp eval), mục `president-2020-f51c35b5` báo `duplicate` |
| `create_snapshot` gom mọi batch trong DB | Một batch có mẫu xe ngoài `vehicles.yaml` hoặc thiếu chunk làm cả snapshot dừng | Thêm mẫu xe vào `vehicles.yaml` hoặc ingest tài liệu trước khi chạy `ingest_tool_data` |

Runtime OCR chỉ đọc `resources/ocr` bên trong app; khi deploy/copy app vào
container phải giữ thư mục này cùng `src` và `configs`. Không cần copy `reports`
hay `experiments`. Crop render lệch SHA tham chiếu sẽ dừng, không ghi đè ảnh
bằng một kết quả chưa xác minh; kiểm tra phiên bản PyMuPDF/source trước khi chạy lại.
