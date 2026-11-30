# app — Team 4.1

[Trang team](../../teams/team-4.1/README.md) · [Quy chuẩn chung](../README.md) · [Spec nháp](SPEC.md) · [Thiết kế hệ thống](docs/ARCHITECTURE.md) · [Data contract](docs/DATA-CONTRACT.md)

Đặt app của Team 4.1 trong thư mục này; không sửa artifact của team khác nếu chưa thống nhất. Sản phẩm phát triển liên tục qua 5 tuần, không sao chép code theo tuần.

**Trạng thái trên `feat/team-4.1/w02-agents-tools`:** ingestion, pgvector/BM25/hybrid,
agent gọi đủ 9 tool, API review/trace/snapshot và form liên hệ riêng đã có code.
Migration mới nhất: `0006_agent_tools`. Dữ liệu nghiệp vụ cần nhập bundle đã đối chiếu nguồn
và phát hành snapshot. Xem [báo cáo triển khai, cấu trúc và workflow](docs/AGENT-TOOLS-IMPLEMENTATION.md).
**Bắt đầu từ [Quickstart](docs/QUICKSTART.md)**: cài đặt và tạo dữ liệu mẫu chung cho cả team.
Gọi retrieval từ code: [docs/RETRIEVAL.md](docs/RETRIEVAL.md). Chi tiết ingestion:
[docs/INGESTION.md](docs/INGESTION.md).
Generation (OpenAI / OpenRouter / Gemini, prompt `answer.v2`, citation `[n]`) đã có:
[docs/GENERATION.md](docs/GENERATION.md). API (FastAPI) và giao diện React (`frontend/`) đã nối service thật; cách chạy ở phần dưới.

## Stack

Python 3.11 · FastAPI · React + Vite (`frontend/`) · Supabase (PostgreSQL + pgvector; local qua Docker là tùy chọn, chỉ đổi `DATABASE_URL`) · BM25 tính trong Python · cài dependency bằng `pip install -r requirements.txt`.

## Cấu trúc thư mục

```text
app/team-4.1/
├── pyproject.toml              # Metadata + config cho ruff, pytest (pythonpath)
├── requirements.txt            # Runtime, pin ==
├── requirements-dev.txt        # + pytest, ruff
├── .python-version
├── .env.example                # Placeholder; copy thành .env
├── docker-compose.yml          # Tùy chọn: Postgres 16 + pgvector local
├── src/                        # Package gốc: from src.core import ...
│   ├── core/                   # Hạ tầng dùng chung, không chứa logic nghiệp vụ
│   │   ├── config.py           # Đọc configs/*.yaml + .env
│   │   ├── logging.py
│   │   └── errors.py
│   ├── domain/                 # Model thuần, không import layer nào khác
│   │   ├── documents.py        # Document, Chunk, Provenance
│   │   └── citations.py
│   ├── ingestion/              # file local → validate → parse → chunk
│   │   ├── locations.py        # Chuẩn hóa snapshot địa điểm local
│   │   ├── parsers/            # pdf, markdown; html, csv (tuần 2)
│   │   ├── chunkers/           # fixed-size; table-aware (tuần 3)
│   │   ├── validate.py
│   │   └── pipeline.py         # Ghép các bước lại
│   ├── indexing/               # Ghi index: bm25.py, vector.py
│   ├── retrieval/              # Đọc index: bm25.py, dense.py, hybrid.py (RRF), factory.py
│   ├── tools/                  # 9 tool, input/schema, registry, runtime pin snapshot
│   ├── agent/                  # LLM loop, policy, evidence, budget và trace
│   ├── review/                 # Nháp, contact, duyệt/revision/audit, publish/rollback
│   ├── generation/
│   │   ├── llm/                # openai_compat.py: OpenAI / OpenRouter / Gemini
│   │   ├── prompts.py          # Load configs/prompts/*.vN.md, format context [n]
│   │   ├── citation.py         # Parse marker [n] → Citation, quyết định behavior
│   │   └── answer.py           # answer_question: context → Answer
│   ├── storage/                # db.py (engine/session) + repositories/
│   └── api/                    # FastAPI
│       ├── main.py
│       ├── deps.py
│       ├── routes/             # agent.py, ingest.py, search.py, tools.py, vehicles.py
│       └── schemas/            # Request/response Pydantic (tách khỏi domain)
├── scripts/
│   ├── scrape.py               # CLI thu thập 6 nhóm
│   ├── ingest.py               # Ghép adapter file local với pipeline
│   └── scape/
│       ├── inputs.py           # Catalog → (Path, Document), chỉ đọc local
│       ├── common/             # HTTP, SourceEntry, catalog atomic, đường dẫn raw
│       │   ├── http.py
│       │   ├── catalog.py
│       │   └── paths.py
│       ├── locators.py         # Địa điểm VinFast
│       ├── vinfastvn.py        # Trang xe của nguồn phân phối, xuất file để đối chiếu
│       ├── brochures.py
│       ├── manuals/            # cli.py, api.py, discovery.py, pdf.py, html.py, storage.py
│       ├── warranty/           # cli.py, schema.py, discovery.py, download.py
│       └── sales/              # cli.py, schema.py, discovery.py, download.py
├── configs/
│   ├── base.yaml               # Chunking, top_k, RRF, generation
│   └── prompts/answer.v1.md    # Prompt có version
├── migrations/versions/        # Alembic migration (thêm khi dựng schema)
├── frontend/                   # Giao diện React + Vite (xem frontend/README.md)
├── tests/
│   ├── unit/                   # Cấu trúc giống src/
│   ├── integration/            # Cần DB (Supabase hoặc docker compose)
│   └── fixtures/               # Tài liệu nhỏ, giả lập
└── docs/adr/                   # Quyết định kỹ thuật
```

Quy tắc import (chỉ đi theo chiều mũi tên; `core` dùng được ở mọi nơi; `domain` không import module nào khác):

```text
api       ─► retrieval, generation ─► storage ─► domain
ingestion ─► indexing              ─► storage ─► domain
```

Thư mục liên quan ở cấp repo:

- [data/team-4.1/manifest/brochures.yaml](../../data/team-4.1/manifest/brochures.yaml): brochure PDF riêng; chạy `python -m scripts.scrape brochures`.
- [data/team-4.1/manifest/manuals.yaml](../../data/team-4.1/manifest/manuals.yaml): hướng dẫn PDF/HTML; chạy `python -m scripts.scrape manuals collect`.
- [data/team-4.1/manifest/warranty_books.yaml](../../data/team-4.1/manifest/warranty_books.yaml): sổ bảo hành PDF; chạy `python -m scripts.scrape warranty collect`.
- [data/team-4.1/manifest/sales_policies.yaml](../../data/team-4.1/manifest/sales_policies.yaml): chính sách bán hàng PDF theo nhóm/năm; chạy `python -m scripts.scrape sales discover` rồi `sales collect`.
- [data/team-4.1/manifest/sources.yaml](../../data/team-4.1/manifest/sources.yaml): nguồn đã xác minh ngoài các catalog nhóm, gồm ERG VF 3. Tài liệu gốc để trong `data/team-4.1/raw/`, đã gitignore.
- [evals/team-4.1/datasets/](../../evals/team-4.1/datasets/): bộ câu hỏi ≥10 câu/bộ tài liệu, theo schema trong [docs/EVALUATION.md](../../docs/EVALUATION.md).
- [evals/team-4.1/results/](../../evals/team-4.1/results/): kết quả Recall@5/MRR@5 theo commit + config.

Cấu trúc trên là phạm vi tuần 1. Module sau tuần 1 chỉ thêm khi đến tuần tương ứng: `ingestion/dedup.py`, `ingestion/pii.py`, `indexing/snapshot.py` (tuần 2); `retrieval/filters.py` (tuần 3); `agent/`, `tools/`, `review/`, `tracing/` (tuần 4–5).

Thu thập nguồn ngoài do `scripts/scape/` quản lý: discovery, HTTP/browser, tải file,
ghép HTML thành Markdown và cập nhật catalog. Adapter `scripts/scape/inputs.py`
validate catalog, báo các nguồn chưa sẵn sàng và bàn giao file local cùng `Document`
cho ingestion. `src/ingestion/` không import collector hoặc HTTP client.
`scripts.ingest` chỉ đọc file đã có; tùy chọn `--fetch` đã bỏ. File thiếu cần chạy
collector trước. Cấu trúc raw và các manifest theo nhóm được giữ nguyên.

<a id="setup-sẽ-hoàn-thiện-khi-có-code"></a>

## Setup

```bash
cd app/team-4.1
python -m venv .venv
.venv\Scripts\activate          # Windows; Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env          # Linux/macOS: cp — điền DATABASE_URL của Supabase
```

Database mặc định là Supabase: bật extension `vector` (Database → Extensions, hoặc `create extension if not exists vector;`), rồi lấy connection string **Session pooler** điền vào `DATABASE_URL`.

Tùy chọn chạy local (offline hoặc test integration): `docker compose up -d`, rồi đổi `DATABASE_URL` sang dòng local trong `.env.example`.

Mọi lệnh chạy từ `app/team-4.1/`; code import theo dạng `from src.<module> import ...`:

```bash
python -m alembic upgrade head       # Schema documents, chunks, chunk_embeddings, locations
python -m scripts.ingest --help      # CLI ingestion
uvicorn src.api.main:app --reload   # API
cd frontend && npm install && npm run dev  # UI (terminal khác), mở http://localhost:5173
python -m pytest tests/unit -q       # Không cần DB
```

Lệnh ingest file, manifest và kiểm thử PostgreSQL nằm trong
[docs/INGESTION.md](docs/INGESTION.md).

## Thu thập dữ liệu

Bốn luồng tài liệu chính thức dùng cùng CLI; xem [hướng dẫn ingestion](docs/INGESTION.md)
và [hướng dẫn dữ liệu](../../data/team-4.1/README.md):

```bash
python -m scripts.scrape brochures --dry-run
python -m scripts.scrape manuals discover
python -m scripts.scrape manuals collect --dry-run
python -m scripts.scrape warranty discover
python -m scripts.scrape warranty collect --dry-run
python -m scripts.scrape sales discover
python -m scripts.scrape sales collect --dry-run
```

Chạy từ `app/team-4.1/`, dùng CLI chung `scripts/scrape.py`. Các module theo nhóm
nằm trong `scripts/scape/`:

```bash
python -m scripts.scrape --help
python -m scripts.scrape vinfastvn --help
python -m scripts.scrape vinfastvn --list-urls
python -m scripts.scrape vinfastvn
python -m scripts.scrape vinfastvn https://vinfastvn.vn/vinfast-vf-3/
python -m scripts.scrape vinfastvn --skip-images
python -m scripts.scrape locators --help
python -m scripts.scrape locators --city hanoi hcmc
python -m scripts.scrape locators --input ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-2540.json --out ../../data/team-4.1/processed/vinfast_locators
```

`locators` xuất CSV/JSON theo nhóm địa điểm và provenance. Mặc định raw và kết quả nằm
trong `DATA_DIR/raw/` và `DATA_DIR/processed/`. Thu thập xong chưa tự ingest.

`vinfastvn` được khôi phục để thu thập thông tin trang xe phục vụ đối chiếu.
Kiểm kê nguồn, xử lý, artifact và phần còn thiếu trước ingest:
[VINFASTVN-WORKFLOW](docs/VINFASTVN-WORKFLOW.md).
Không truyền URL sẽ tự lấy danh sách từ WooCommerce Store API và crawl từng trang;
`--list-urls` chỉ lấy danh sách. Script kiểm tra robots.txt và nghỉ 2 giây giữa
các trang. Nội dung gồm giá và điều kiện, khuyến mại, màu xe, tổng quan, nội thất,
ngoại thất, an toàn, vận hành, thông số và gallery ảnh. Màu giữ nhãn nguồn, mã hiển thị
hex, mã màu nếu nguồn ghi rõ, nhóm/phụ phí, ảnh mẫu màu và ảnh xe theo `data-index`;
không suy đoán mã sơn từ tên file. Bảng xuất thành lưới Markdown/JSON và giữ HTML
với `rowspan`/`colspan` trong `tables_html` để đối chiếu.

Mỗi trang giữ HTML gốc trong `DATA_DIR/raw/vinfastvn/`, JSON/Markdown trích xuất trong
`DATA_DIR/processed/vinfastvn/<slug>/`. `--out PATH` đổi thư mục processed.
JSON có URL, ngày tải, checksum HTML và `official_vinfast_domain: false`.
Ảnh ở mọi mục, gallery và mẫu màu được tải mặc định về
`DATA_DIR/raw/vinfastvn/images/<slug>/`. Collector ưu tiên ảnh gốc/ảnh lớn nhất
trong `srcset`, giữ URL, alt, các kích thước và checksum/file local trong `images`.
Markdown tham chiếu URL nguồn; ảnh thông số/bảng dạng ảnh được giữ nguyên, chưa OCR.
`--skip-images` chỉ lưu URL ảnh; `--data-dir PATH` đổi cả raw lẫn processed.
`processed/vinfastvn/crawl-report.json` được cập nhật sau mỗi xe, ghi số bảng,
màu, ảnh, lỗi tải và các mục không có nội dung trên nguồn. Nếu một trang/ảnh lỗi,
collector vẫn xử lý phần còn lại, trả exit code 1 và ghi rõ `error`/`partial`.
Collector đăng ký ứng viên trong `manifest/vinfastvn.yaml`, dùng checksum Markdown;
HTML có sidecar riêng để giữ checksum và ngày tải nguồn. Collector chưa ghi DB.
Nguồn này là trang phân phối; giá và thông số cần đối chiếu nguồn chính thức.
Corpus trả lời vẫn theo chính sách nguồn chính thức của
[ADR 0004](docs/adr/0004-structured-tables-official-only.md).

Chuẩn bị chung cho tất cả luồng sau khi thu thập:

```bash
.venv/bin/python -m scripts.prepare_ingest
```

Đầu ra `data/team-4.1/processed/ingest_ready/` gồm `documents.yaml`,
`review_candidates.yaml`, `plan.yaml`, `REPORT.md` và `report.json`.
[Contract bàn giao](docs/INGEST-PREPARATION.md) mô tả trạng thái và cách chạy lại.
[Báo cáo thống kê ngày 10/11/2026](docs/INGEST-READINESS-2026-11-10.md)
ghi kết quả tải nguồn, kiểm tra kỹ thuật và toàn bộ danh sách bàn giao.

Raw của scraper được chia theo nguồn:

```text
data/team-4.1/raw/
├── vinfastvn/          # HTML/ảnh gốc; Markdown/JSON ở processed/vinfastvn/
└── vinfast_locators/   # JSON gốc tải từ CDN địa điểm VinFast
```

Nạp locator vào bảng PostgreSQL `locations` bằng CLI riêng; raw được kiểm tra checksum
và chuẩn hóa trước khi upsert, không áp dụng bộ lọc Hà Nội/TP.HCM:

```bash
python -m alembic upgrade head
python -m scripts.ingest_locations --input ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-2540.json --dry-run
python -m scripts.ingest_locations --input ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-2540.json
```

Scraper tạo sidecar `*.meta.json` cạnh file raw; snapshot cũ có thể chỉ định
`--provenance path/to/provenance.json`. Hướng dẫn, schema và quy tắc cập nhật:
[docs/LOCATIONS.md](docs/LOCATIONS.md).

## Demo UI

Chạy demo UI không cần DB hay API key (service giả đọc `tests/fixtures/contract/`):

```bash
USE_FAKES=1 uvicorn src.api.main:app --reload     # Windows PowerShell: $env:USE_FAKES=1
cd frontend && npm run dev                         # terminal khác, mở http://localhost:5173
```

Giao diện React gọi `POST /api/v1/agent/chat` qua proxy `/api` của Vite; cách kiểm tra thủ công ở
[frontend/README.md](frontend/README.md). Streamlit đã bỏ ([ADR-0002](docs/adr/0002-ui-streamlit.md)).

### OCR PDF cục bộ

Pipeline OCR dùng chung nhận PDF, cấu hình và output riêng theo tài liệu; có resume,
correction khóa theo checksum và bộ review từng trang. Xem [hướng dẫn OCR](docs/OCR.md).
Ba cuốn đã review dùng `REVIEWED_OCR=1` và cùng luồng prepare/ingest/index/API với
PDF/HTML/Markdown khác; xem [Data Quickstart](docs/DATA-QUICKSTART.md).
Engine OCR vẫn là dependency tùy chọn (`requirements-ocr.txt`) cho scan mới;
đọc bản review trong Git không cần cài engine hoặc chạy OCR lại.
