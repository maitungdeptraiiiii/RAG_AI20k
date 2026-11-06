# Ingestion tuần 1 — Team 4.1, owner A

> Resolver của `scripts.ingest` đọc brochure từ `raw/brochures/`, PDF hướng dẫn
> từ `raw/manuals/`, Markdown hướng dẫn từ `derived/manuals/` và chính sách
> bảo hành từ `derived/warranty-policies/`.

[README](../README.md) · [Data contract](DATA-CONTRACT.md)

Pipeline đã triển khai PDF có text và Markdown → chunk → PostgreSQL → JSONL/snapshot.
Docker local và Supabase dùng cùng schema; thay `DATABASE_URL` để đổi môi trường.
Phần này không gọi embedding/LLM hoặc build retrieval index. API/UI vẫn do E tích hợp.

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

Manifest nằm ở `data/team-4.1/manifest/sources.yaml`, tính từ root repo.
Mỗi entry khớp **toàn bộ model `Document`**, không có trường `id`, `url`, `checksum`
hay `local_path`. Các trường bắt buộc:

### Tải tự động từ URL và điền checksum

Để không phải tải từng tệp thủ công, khai báo metadata cho từng tài liệu trong
`sources.yaml`. Khi mới khai báo, có thể để `checksum_sha256: null` và
`retrieved_at: null`; không bỏ các trường metadata bắt buộc khác. Ghi nguồn/trạng
thái khảo sát trong `data/team-4.1/manifest/catalog.yaml` như trước.

Từ thư mục `app/team-4.1/`, chạy:

```bash
python -m scripts.download_sources
```

Script tải brochure vào `data/team-4.1/raw/brochures/<doc_id>.pdf`, nhận diện
PDF hướng dẫn trong `raw/manuals/`, Markdown hướng dẫn trong `derived/manuals/`
và bản chính sách trong `derived/warranty-policies/`. Script
kiểm tra URL HTTPS theo allowlist VinFast, kiểm tra PDF/UTF-8, tính SHA-256 và ghi
`checksum_sha256` cùng `retrieved_at` trở lại `sources.yaml`. Nếu manifest đã có
checksum, checksum tải về phải khớp; thay đổi nội dung cần dùng `doc_id` mới để
giữ phiên bản cũ. Mỗi lần tải thành công, script lưu file và cập nhật manifest
ngay để có thể chạy lại nếu một nguồn khác lỗi. File raw đã có và khớp checksum
sẽ được giữ nguyên, không tải lại.

Sau khi các file nguồn đã có đủ, ingest theo manifest:

```bash
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml
```

### Chính sách bảo hành trích từ sổ bảo hành

Danh sách sổ PDF, checksum PDF gốc và dải trang của riêng mục **Chính sách bảo hành**
nằm trong `data/team-4.1/manifest/warranty_books.yaml`. Chạy từ thư mục app:

```bash
python -m scripts.extract_warranty_policies --fetch
```

Lệnh lưu PDF gốc vào `raw/warranty-books/`, xác minh checksum, rồi tạo một file
`derived/warranty-policies/<slug>-warranty-policy-vi.md` cho mỗi xe. Các bản
Markdown đã được đăng ký trong `sources.yaml` với `format: markdown`,
`source_uri` là URL PDF chính thức và
checksum của bản trích. Nếu file Markdown bị mất, chạy lại lệnh trích xuất trước
khi chạy `scripts.download_sources` hoặc `scripts.ingest`.

Ví dụ phần nguồn trước lần chạy downloader:

```yaml
sources:
  - doc_id: vf6-brochure-vi-2026
    title: Brochure VinFast VF 6
    source_uri: https://static-cms-prod.vinfastauto.com/example.pdf
    format: pdf
    doc_type: spec_sheet
    model: VF 6
    language: vi
    checksum_sha256: null
    retrieved_at: null
```

`catalog.yaml` dùng để theo dõi trang đầu mối và trạng thái khảo sát; downloader
đọc `sources.yaml`, nơi chứa từng tài liệu cần tải. Thêm một brochure vào catalog
không tự động tải brochure đó cho đến khi có mục tài liệu tương ứng trong
`sources.yaml`. Dùng cùng `doc_id` ở mục `documents` trong catalog và mục nguồn
trong manifest để liên kết hai bản ghi.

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

Lệnh ingestion cũng có tuỳ chọn tải trực tiếp PDF từ URL khi checksum đã có sẵn.
Các bản Markdown trong `derived/` phải được tạo trước bằng script trích xuất;
`--fetch` sẽ dùng file Markdown tại chỗ. Dùng downloader ở trên khi cần tính
checksum tự động:

```bash
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml --fetch
```

Tải có timeout, giới hạn mặc định 100 MB và xác minh checksum trước khi thay file cache.
Không tự cập nhật checksum nếu nguồn thay đổi. Mỗi tài liệu là một transaction:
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
  Trang rỗng không tạo chunk. PDF scan cần OCR, không thuộc tuần 1; file được mã hóa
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
