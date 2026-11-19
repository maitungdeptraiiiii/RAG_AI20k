# Ingestion tuần 1 — Team 4.1, owner A

> Resolver của `scripts.ingest` đọc brochure từ `raw/brochures/`, PDF hướng dẫn
> từ `raw/manuals/pdf/`, Markdown hướng dẫn từ `processed/manuals/markdown/` và sổ
> bảo hành PDF nguyên bản từ `raw/warranty/`.

[README](../README.md) · [Data contract](DATA-CONTRACT.md)

Trước ingest nhiều workflow, chạy [prepare_ingest](INGEST-PREPARATION.md) để tạo
`processed/ingest_ready/documents.yaml`, kế hoạch locator riêng và báo cáo checksum/parse.
Manifest bàn giao chỉ gồm các nguồn qua kiểm kỹ thuật và thuộc phạm vi đã chọn.

Pipeline đã triển khai PDF có text và Markdown → chunk → PostgreSQL → JSONL/snapshot.
Docker local và Supabase dùng cùng schema; thay `DATABASE_URL` để đổi môi trường.
Ingest không gọi embedding hoặc build retrieval index. Với PDF, ingest gọi VLM để mô tả hình,
xem [Hình trong PDF](#hình-trong-pdf). API/UI vẫn do E tích hợp.

## 1. Chuẩn bị môi trường

Mọi lệnh dưới chạy từ `app/team-4.1/`, trừ lệnh `cd` đầu tiên.
Python >=3.11; phiên bản mục tiêu của nhóm là 3.11.

```bash
cd app/team-4.1
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Windows PowerShell: tạo venv bằng `python`, kích hoạt bằng
`.venv\Scripts\Activate.ps1`, copy bằng `Copy-Item .env.example .env`.

Trong `.env`, dùng URL local có sẵn trong `.env.example`:

```dotenv
DATABASE_URL=postgresql+psycopg://carassist:carassist@localhost:5432/carassist
DATA_DIR=../../data/team-4.1
CONFIG_PATH=configs/base.yaml
```

Không cần `OPENAI_API_KEY` hoặc các biến LLM để chạy ingestion.
Biến môi trường shell ưu tiên hơn `.env`. Đường dẫn tương đối trong các option CLI,
`DATA_DIR` và `CONFIG_PATH` được tính từ `app/team-4.1/`.

## 2. Khởi động DB và migration

```bash
docker compose up -d db
docker compose ps
python -m alembic upgrade head
python -m alembic current
```

Chờ service `db` healthy trước khi chạy migration. Nếu đang khởi động thì xem
`docker compose logs db`. Migration `0001` bật extension `vector`, tạo `documents`
và `chunks`; migration `0002` của B cần `down_revision = "0001"`.
Không tự tạo schema bằng `metadata.create_all()` khi chạy ứng dụng.

Với Supabase, điền Session pooler URL vào `.env`, bật extension `vector` và chạy
cùng lệnh Alembic. Không cần chạy Docker cho môi trường này.

## 3. Ingest một file local

Chỉnh metadata mẫu theo tài liệu của bạn. Ít nhất cần `doc_type`;
không đoán đời xe hoặc ngày hiệu lực khi nguồn không ghi.

```bash
python -m scripts.ingest --help
python -m scripts.ingest --file /duong/dan/manual.pdf --metadata configs/ingestion/upload.example.yaml
python -m scripts.ingest --file /duong/dan/policy.md --metadata /duong/dan/policy-metadata.yaml
```

Metadata của policy có thể là:

```yaml
doc_type: warranty_policy
title: Chính sách bảo hành — điền đúng tên tài liệu
model: null
model_year: null
language: vi
effective_date: null
# source_uri: URL gốc đã xác minh (nếu có)
```

CLI tính checksum từ bytes gốc. Nếu metadata không cung cấp `doc_id`, ID là
`upload-<sha256[:12]>`. Nếu bạn cung cấp checksum, nó phải khớp file.
`retrieved_at` mặc định là thời điểm chạy UTC, còn `effective_date` giữ `null`
nếu chưa biết. Có thể cung cấp metadata bằng YAML hoặc JSON.

Mỗi lần ingest thành công in một dòng JSON với `status: stored` hoặc `duplicate`,
số trang/mục, số chunk và warning. `stored` chỉ nghĩa là đã commit vào DB.
Sau đó CLI export toàn bộ corpus và in `snapshot_id`.

## 4. Ingest theo manifest

Thu thập nguồn ngoài nằm trong `scripts/scape/`. Các schema catalog bảo hành và
bán hàng ở `scripts/scape/{warranty,sales}/schema.py`; HTTP, ghi catalog atomic
và resolver đường dẫn ở `scripts/scape/common/`. Adapter `scripts/scape/inputs.py`
validate toàn bộ catalog, báo nguồn thiếu checksum/ngày tải rồi chọn tài liệu
sẵn sàng. `load_local_inputs()` chỉ đọc, không gọi mạng hoặc sửa catalog.
File local thiếu/rỗng được báo trước khi mở kết nối DB, kèm hướng dẫn chạy collector.

`scripts/ingest.py` ghép adapter với pipeline. `src/ingestion/` chỉ nhận file local
và `Document` để kiểm tra checksum, parse, chuẩn hóa và chunk; không import
collector hoặc HTTP client. Storage/export giữ luồng hiện tại. `ingest --fetch`
đã bỏ; chạy thu thập và ingest thành hai lệnh riêng.

Manifest brochure ở `data/team-4.1/manifest/brochures.yaml`, hướng dẫn sử dụng
ở `data/team-4.1/manifest/manuals.yaml`; sổ bảo hành ở
`data/team-4.1/manifest/warranty_books.yaml`; bán hàng ở
`data/team-4.1/manifest/sales_policies.yaml`, tính từ root repo.
Mỗi entry khớp **toàn bộ model `Document`**, không có trường `id`, `url`, `checksum`
hay `local_path`. Các trường bắt buộc:

### Brochure: thu thập và ingest riêng

Brochure được khai báo trong `brochures.yaml`, không lặp lại trong `sources.yaml`.
Manifest dùng khóa `sources:` và metadata `Document`; trước lần tải đầu,
`checksum_sha256` và `retrieved_at` có thể để `null`. Collector chỉ chấp nhận PDF
`spec_sheet`, kiểm tra URL VinFast, định dạng PDF, kích thước và checksum.

Từ `app/team-4.1/`, chạy:

```bash
python -m scripts.scrape brochures --dry-run
python -m scripts.scrape brochures
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/brochures.yaml
```

PDF và provenance nằm ở `raw/brochures/<doc_id>.pdf` và `<doc_id>.meta.json`.
Báo cáo từng lượt ở `processed/brochures/<run_id>/report.json`. Collector cập nhật
metadata vào `brochures.yaml`; lỗi từng tài liệu được ghi báo cáo và không làm bỏ
qua các brochure còn lại. File hợp lệ đã có được giữ nguyên cùng ngày tải.
Xem [hướng dẫn brochure](../../../data/team-4.1/README.md#thu-thập-brochure-pdf).

### Hướng dẫn sử dụng: PDF và HTML chuyển thành Markdown

```bash
python -m scripts.scrape manuals discover
python -m scripts.scrape manuals collect --dry-run
python -m scripts.scrape manuals collect
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/manuals.yaml
```

Survey nằm ở `manual_survey.yaml`; collector tự đăng ký tài liệu hoàn tất vào
`manuals.yaml` theo schema `Document`. PDF nằm trong `raw/manuals/pdf/`; hướng dẫn
HTML ghép thành một `.md` trong `processed/manuals/markdown/`. JSON phản hồi từng chương giữ nguyên nguồn
trong `raw/manuals/api/`, không đi qua ingestion. Không dùng `derived/`
cho nhóm hướng dẫn. Report từng lượt ở `processed/manuals/<run_id>/report.json`.
Giữ nguyên tài liệu đã đăng ký khi lần thu thập mới lỗi hoặc đổi checksum.
`manuals.yaml` chỉ chứa tài liệu hoàn tất. Mục pending thuộc `manual_survey.yaml`;
collector từ chối catalog chưa hoàn tất trước khi thu thập, không lọc bỏ rồi ghi đè nguồn.
PDF tối đa 200 MB có thể thu thập bằng CLI manuals. Tải bằng collector trước,
sau đó ingest file local.

### Tải tài liệu thuộc các nhóm còn lại

`sources.yaml` giữ nguồn ERG VF 3 đã xác minh từ nhánh gốc. Có thể khai báo tài liệu
ngoài bốn nhóm trong file này; không sao chép các nguồn đã có manifest riêng. Downloader chung vẫn có thể tải PDF
và kiểm tra các bản Markdown đã được tạo bằng collector/trích xuất tương ứng:

```bash
python -m scripts.download_sources
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml
```

Downloader và ingestion dùng chung resolver đường dẫn. Checksum và thời điểm tải
được cập nhật sau mỗi tài liệu thành công; nguồn thay đổi checksum cần được kiểm
tra và đăng ký phiên bản mới.
`download_sources` đọc `DATA_DIR` qua settings; `--data-dir` ghi đè cấu hình.
Nếu không truyền `--manifest`, catalog mặc định là `DATA_DIR/manifest/sources.yaml`.

### Sổ bảo hành: catalog gộp, đầu ra chỉ PDF

```bash
python -m scripts.scrape warranty discover
python -m scripts.scrape warranty collect --dry-run
python -m scripts.scrape warranty collect
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/warranty_books.yaml
```

`warranty_books.yaml` là catalog duy nhất: `sources` theo `Document`, `discovery`
chứa ba trang đầu mối và metadata thu thập. Collector tải sổ nguyên bản vào
`raw/warranty/<doc_id>.pdf`; không trích dải trang hay xuất Markdown. Ngày tải và
checksum được cập nhật sau từng PDF thành công. Loader chỉ chuyển các mục đã có
checksum/ngày tải thành `Document`; các mục pending không được đưa vào ingestion.
Catalog vẫn được validate đầy đủ trước khi lọc.

Report ở `processed/warranty/<run_id>/report.json`. Dùng CLI warranty để thu thập;
`download_sources` không xử lý catalog discovery. Ingestion lấy toàn bộ sổ PDF và
trích dẫn theo trang. Ba PDF đã review dùng `REVIEWED_OCR=1` theo
[Data Quickstart](DATA-QUICKSTART.md); scan mới cần OCR/review riêng.
ID PDF khác ID Markdown trích đoạn
trước đây; không tái sử dụng ID cũ cho checksum mới hoặc tự xóa dữ liệu DB cũ.

`catalog.yaml` theo dõi trang đầu mối và trạng thái khảo sát. Các collector dùng
manifest riêng theo nhóm; brochure đọc `brochures.yaml`, hướng dẫn đọc `manuals.yaml`, bảo hành đọc `warranty_books.yaml`, bán hàng đọc
`sales_policies.yaml`. Dùng cùng `doc_id` trong
catalog và manifest để liên kết hai bản ghi. Thêm URL vào catalog chưa tự tải file.

### Chính sách bán hàng: discovery theo nhóm/năm, chỉ PDF

```bash
python -m scripts.scrape sales discover
python -m scripts.scrape sales collect --dry-run
python -m scripts.scrape sales collect
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sales_policies.yaml
```

Mặc định chỉ thu thập mục năm 2026 cho ô tô và xe máy điện. Catalog gộp
`sales_policies.yaml` giữ `sources`, `discovery` và `validity` đã duyệt. Năm
lưu trữ lấy từ nhóm/mục trên trang, độc lập với ngày hiệu lực trong PDF.
Đầu ra chỉ có `raw/sale-policies/<doc_id>.pdf`; trạng thái nằm trong catalog,
không xuất thêm HTML, Markdown, sidecar hay report. Metadata và thời hạn cũ
được giữ nguyên; tải PDF không tự trích xuất hoặc áp dụng thời hạn mới.

Dùng `--vehicle-group cars|motorcycles`, `--year 2026` để lọc phạm vi;
`collect --doc-id ID`, `--limit N` để chọn tài liệu. `discover --browser`
(dùng Chrome/Playwright đã cài), hoặc `--html-file PATH` để đọc trang đã lưu khi
HTTP bị chặn. Với HTML không còn heading nhóm/năm, chỉ định đúng một nhóm/một
năm. Discovery báo thiếu phạm vi sẽ trả exit code 1 và giữ các bản ghi cũ.
Loader ingest chỉ đọc mục đủ checksum và ngày tải. `download_sources` không
xử lý catalog gộp. Xem [hướng dẫn sales](../../../data/team-4.1/README.md#thu-thập-chính-sách-bán-hàng-sales).

### Các trường manifest sau khi tải

```yaml
sources:
  - doc_id: vf8-2024-manual-vi
    title: Điền tên tài liệu đã xác minh
    source_uri: https://example.org/replace-with-verified-source.pdf
    format: pdf
    doc_type: manual
    checksum_sha256: REPLACE_WITH_REAL_64_HEX_SHA256
    retrieved_at: REPLACE_WITH_REAL_ISO8601_TIMESTAMP_WITH_TIMEZONE
    model: VF 8
    model_year: 2024
    language: vi
    effective_date: null
    license_note: Điền điều kiện sử dụng nguồn
```

Ví dụ trên chỉ minh họa schema, **không phải nguồn chạy được**. Với Markdown,
dùng `format: markdown`. Xác minh checksum bằng `sha256sum /duong/dan/file`.
Đặt file vào đúng thư mục theo `doc_type` và `format` như đầu tài liệu rồi chạy:

```bash
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml
```

Với manifest thông thường, dùng downloader riêng để tải PDF hoặc nguồn Markdown
trực tiếp trước khi ingest. Markdown ghép từ HTML phải được collector tương ứng
tạo sẵn. Các catalog gộp bảo hành/bán hàng dùng `scripts.scrape GROUP collect`:

```bash
python -m scripts.download_sources --manifest ../../data/team-4.1/manifest/sources.yaml
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml
```

Downloader có timeout, giới hạn mặc định 100 MB và xác minh checksum trước khi
thay file cache. Ingestion xác minh lại bytes local trước khi parse; nguồn thay
đổi checksum cần đăng ký phiên bản mới. Mỗi tài liệu là một transaction:
nếu tài liệu tiếp theo lỗi, tài liệu trước đó đã commit vẫn còn trong DB.
CLI dừng với exit code 1; có thể chạy lại sau khi sửa hoặc dùng `--export-only`
để export phần đã lưu.

## 5. Dữ liệu bàn giao

```bash
python -m scripts.ingest --export-only
```

Đầu ra ở `data/team-4.1/processed/`:

- `chunks.jsonl`: mỗi dòng là một `Chunk` đúng domain contract, sắp xếp ổn định.
- `snapshot.json`: ID, checksum nguồn, config chunker, số lượng và SHA256 của JSONL.

Snapshot lấy từ một transaction `REPEATABLE READ`. Mỗi file được ghi thay thế
nguyên tử; hai file không phải một transaction filesystem. Consumer cần kiểm tra
`chunks_sha256` trong metadata trước khi dùng, và thử đọc lại nếu gặp export đồng thời.

`snapshot_id = snap-YYYYMMDD-<8 hex>`: ngày là ngày UTC tải nguồn mới nhất trong
corpus; hash dựa trên danh sách document ID/checksum đã sắp xếp và cấu hình chunker.
Nhờ vậy cùng corpus/config giữ cùng ID khi export lại. `created_at` là thời điểm export.
Raw/processed/index không commit; manifest và metadata nguồn không có bí mật được commit.

## 6. Quy tắc parsing và chunking

- PDF: một `PageText` mỗi trang vật lý từ 1, giữ cả trang rỗng và nhãn trang.
  Trang rỗng không tạo chunk. PDF scan đã đăng ký có thể dùng bản review với
  `REVIEWED_OCR=1`; scan mới cần OCR/review riêng. File được mã hóa
  bằng mật khẩu khác rỗng bị từ chối.
- Markdown: UTF-8, H1 kiểu `#` hoặc Setext `===`; bỏ qua heading trong fenced code.
  Heading con được giữ nguyên trong text. Preamble hoặc file không có H1 dùng
  `Document.title` làm mục gốc. Heading H1 tạo evidence unit trùng nhau bị từ chối
  để tránh nhãn bằng chứng mơ hồ.
- Text NFC, giữ chữ hoa/thường và dấu. Chunk mặc định 800 ký tự, overlap 100.
  Không ghép xuyên trang PDF hoặc xuyên mục H1 Markdown. `section_path` tuần 1 dùng H1.
- Hash config gồm tên/version chunker, quy tắc ranh giới, size và overlap. `seq` bắt đầu 0.
- Trùng checksum giữ nguyên document/chunk đã lưu, kể cả upload dưới tên/ID khác.
  Đổi size rồi ingest lại không tự re-chunk. Export yêu cầu corpus dùng cùng config
  đang chọn, tránh gắn nhầm snapshot/config. Re-chunk và mixed-config corpus cần thiết kế riêng.
- `doc_id` đã tồn tại nhưng checksum khác trả lỗi; dùng ID phiên bản khác cho nội dung mới.

## 7. Kiểm tra bạn có thể chạy

Các lệnh chỉ kiểm tra code, không cần Docker:

```bash
python -m ruff check src/ingestion src/storage scripts/ingest.py migrations tests
python -m ruff format --check src/ingestion src/storage scripts/ingest.py migrations tests
python -m pytest tests/unit -q
```

Integration tests cần DB PostgreSQL + pgvector local đã chạy. Tests tạo schema ngẫu nhiên,
chạy migration rồi xóa **schema test đó** sau mỗi case; không xóa bảng app của bạn.
Role cần quyền tạo schema và extension `vector` phải sẵn có hoặc tạo được.

Đặt `TEST_DATABASE_URL` trong `.env` (xem `.env.example`), hoặc export trong shell (ưu tiên
hơn `.env`). Biến này tách khỏi `DATABASE_URL` vì test tạo/xóa schema.

Linux/macOS:

```bash
export TEST_DATABASE_URL='postgresql+psycopg://carassist:carassist@localhost:5432/carassist'
python -m pytest tests/integration -q
```

PowerShell:

```powershell
$env:TEST_DATABASE_URL = 'postgresql+psycopg://carassist:carassist@localhost:5432/carassist'
python -m pytest tests/integration -q
```

Các case kiểm tra migration up/down/up, lưu/đọc/xóa, duplicate đồng thời,
rollback khi ghi chunk thất bại, snapshot và CLI PDF + Markdown → JSONL.
Nếu không đặt `TEST_DATABASE_URL`, integration tests được **skip**, không coi là đã pass.
Fixtures là dữ liệu giả lập; không thay thế baseline evaluation trên nguồn VinFast thật.

Smoke test luồng ingest → export → retrieval BM25 (lưới an toàn khi refactor, xem
[REFACTOR-ROADMAP](REFACTOR-ROADMAP.md)): `python -m pytest tests -q -m smoke`. Một test chạy
không cần DB; test còn lại cần `TEST_DATABASE_URL` như trên.

## 8. Tích hợp với B và E

```python
from pathlib import Path

from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.pipeline import IngestionPipeline
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore

engine = make_engine(database_url)
store = PostgresDocumentStore(make_session_factory(engine))
pipeline = IngestionPipeline(store, FixedSizeChunker(chunk_size=800, chunk_overlap=100))
result = pipeline.ingest(Path(upload_path), document)
# result.document, result.chunks, result.num_pages, result.status, result.warnings
# status: stored | duplicate | rechunked | metadata_updated
```

`document` là model `Document` đã hợp lệ; API chuyển upload metadata và tính checksum
trước khi gọi pipeline. E sở hữu `core/config.py`, `api/deps.py` và HTTP response.
Pipeline nhận settings qua constructor, không import config hoặc schema API.

Khi `ingest()` trả về, transaction DB đã commit. E gọi `Indexer.index(result.chunks)`
của B và chỉ trả API `indexed` sau khi indexing thành công. Nếu indexing lỗi thì DB
vẫn đã lưu: có thể gọi indexer lại với chunk của duplicate để khôi phục. Không cần ingest
lại hoặc xóa dữ liệu. Map `UnsupportedFormatError` sang 415, dữ liệu không hợp lệ
sang 422 theo error schema hiện có. Không trả raw database exception ra HTTP.

`read_snapshot()` là tiện ích thêm của concrete store cho CLI; Protocol `DocumentStore`
và các model domain không thay đổi. App cần dispose engine khi shutdown.

## Hình trong PDF

Bật trong `configs/base.yaml`, mục `ingestion.figures`. Mọi PDF đi qua `scripts.ingest` đều được xử lý hình. API upload chưa có bước này:

1. Phân tích trang bằng PyMuPDF: nhận bảng và hộp cảnh báo, rồi tìm vùng hình ở phần còn lại, gồm hình vector và ảnh bitmap.
2. Lưu PNG gốc vào `DATA_DIR/processed/figures/<doc_id>/`.
3. Ghép nhãn trong hình với chú giải ở cùng trang hoặc trang kế tiếp bằng code.
4. Lấy mô tả từ bảng `figures`, chưa có thì gọi VLM. VLM lỗi thì ingest dừng, không ghi gì vào DB.
5. Tạo một chunk `figure_vlm` cho mỗi hình, theo [DATA-CONTRACT mục 3.5](DATA-CONTRACT.md).
6. Cắt icon trong ô bảng, gộp icon trùng bằng perceptual hash, lấy tên và mô tả từ ô cùng hàng, nối với nhãn chỉ thị trong hình. Kết quả vào bảng `icons`.

Cần `LLM_API_KEY`. Model đọc hình đặt ở `ingestion.figures.vlm_model`, độc lập với `LLM_MODEL` của phần trả lời.

Khi đổi `enabled`, `prompt` hoặc `vlm_model`, `chunk_config_hash` đổi theo, nên phải **ingest lại mọi tài liệu**, sau đó chạy `scripts.build_index`. Nếu còn tài liệu chưa ingest lại, export báo `Missing chunk config`.

Tái lập snapshot tuần 1 (`snap-20261102-e41ee057`, 127 chunk): đặt `enabled: false` và ingest trên DB mới.

Mỗi máy gọi VLM riêng nên mô tả, và vì vậy `snapshot_id`, có thể khác nhau giữa các máy.

Giới hạn: API upload vẫn dùng chunker không có hình; chưa ghép chú giải dạng `(A)` trong câu văn; chưa dùng cây mục cho hình; chưa xử lý icon chèn trong dòng chữ; chưa xử lý file ảnh rời.

## Sách hướng dẫn từ om.vinfastauto.com

Nguồn có API trả HTML thì dùng API thay cho PDF: chữ chính xác, có sẵn cây chương mục. Một mục là
một đơn vị bằng chứng theo `section_id` (`om-<id>`), không có số trang. Xe chỉ có PDF (vd. Fadil) thì API không trả `data`.

```bash
python -m scripts.fetch_om --car VF3 --version 2026 --chapter 1272216 --doc-id vinfast-vf3-2026-manual-vi
```

Lệnh tải tuần tự vào `raw/manuals/api/<doc_id>/`, mục đã có thì bỏ qua, rồi gộp thành `processed/manuals/html/<doc_id>.html` để ingest.
