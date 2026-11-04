# app — Team 4.1

[Trang team](../../teams/team-4.1/README.md) · [Quy chuẩn chung](../README.md) · [Spec nháp](SPEC.md) · [Data contract](docs/DATA-CONTRACT.md)

Đặt app của Team 4.1 trong thư mục này; không sửa artifact của team khác nếu chưa thống nhất. Sản phẩm phát triển liên tục qua 5 tuần, không sao chép code theo tuần.

**Trạng thái:** đã triển khai ingestion PDF/Markdown, PostgreSQL storage, export JSONL/snapshot,
retrieval BM25 / dense (pgvector) / hybrid RRF và run file cho Eval (migration `0001`–`0002`).
**Bắt đầu từ [Quickstart](docs/QUICKSTART.md)**: cài đặt và tạo dữ liệu mẫu chung cho cả team.
Gọi retrieval từ code: [docs/RETRIEVAL.md](docs/RETRIEVAL.md). Chi tiết ingestion:
[docs/INGESTION.md](docs/INGESTION.md).
Generation (OpenAI / OpenRouter / Gemini, prompt `answer.v2`, citation `[n]`) đã có:
[docs/GENERATION.md](docs/GENERATION.md). API/UI vẫn là khung để owner tích hợp.

## Stack (dự kiến, chốt trong ADR-0001)

Python 3.11 · FastAPI · Streamlit (UI) · Supabase (PostgreSQL + pgvector; local qua Docker là tùy chọn, chỉ đổi `DATABASE_URL`) · BM25 tính trong Python · cài dependency bằng `pip install -r requirements.txt`.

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
│   ├── ingestion/              # fetch → parse → validate → chunk
│   │   ├── fetchers/
│   │   ├── parsers/            # pdf, markdown; html, csv (tuần 2)
│   │   ├── chunkers/           # fixed-size; table-aware (tuần 3)
│   │   ├── validate.py
│   │   └── pipeline.py         # Ghép các bước lại
│   ├── indexing/               # Ghi index: bm25.py, vector.py
│   ├── retrieval/              # Đọc index: bm25.py, dense.py, hybrid.py (RRF), factory.py
│   ├── generation/
│   │   ├── llm/                # openai_compat.py: OpenAI / OpenRouter / Gemini
│   │   ├── prompts.py          # Load configs/prompts/*.vN.md, format context [n]
│   │   ├── citation.py         # Parse marker [n] → Citation, quyết định behavior
│   │   └── answer.py           # answer_question: context → Answer
│   ├── storage/                # db.py (engine/session) + repositories/
│   └── api/                    # FastAPI
│       ├── main.py
│       ├── deps.py
│       ├── routes/             # chat.py, ingest.py
│       └── schemas/            # Request/response Pydantic (tách khỏi domain)
├── scripts/                    # CLI: ingest, build_index, run_retrieval, ask, run_eval
├── configs/
│   ├── base.yaml               # Chunking, top_k, RRF, generation
│   └── prompts/answer.v1.md    # Prompt có version
├── migrations/versions/        # Alembic migration (thêm khi dựng schema)
├── ui/                         # Giao diện chat + raw chunks
├── tests/
│   ├── unit/                   # Cấu trúc giống src/
│   ├── integration/            # Cần DB (Supabase hoặc docker compose)
│   └── fixtures/               # Tài liệu nhỏ, giả lập
└── docs/adr/                   # ADR-0001: stack
```

Quy tắc import (chỉ đi theo chiều mũi tên; `core` dùng được ở mọi nơi; `domain` không import module nào khác):

```text
api       ─► retrieval, generation ─► storage ─► domain
ingestion ─► indexing              ─► storage ─► domain
```

Thư mục liên quan ở cấp repo:

- [data/team-4.1/manifest/sources.yaml](../../data/team-4.1/manifest/sources.yaml): danh sách nguồn (commit). Tài liệu gốc để trong `data/team-4.1/raw/`, đã gitignore.
- [evals/team-4.1/datasets/](../../evals/team-4.1/datasets/): bộ câu hỏi ≥10 câu/bộ tài liệu, theo schema trong [docs/EVALUATION.md](../../docs/EVALUATION.md).
- [evals/team-4.1/results/](../../evals/team-4.1/results/): kết quả Recall@5/MRR@5 theo commit + config.

Cấu trúc trên là phạm vi tuần 1. Module sau tuần 1 chỉ thêm khi đến tuần tương ứng: `ingestion/dedup.py`, `ingestion/pii.py`, `indexing/snapshot.py` (tuần 2); `retrieval/filters.py` (tuần 3); `agent/`, `tools/`, `review/`, `tracing/` (tuần 4–5).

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
python -m alembic upgrade head       # Schema documents, chunks, chunk_embeddings
python -m scripts.ingest --help      # CLI ingestion
uvicorn src.api.main:app --reload   # API
streamlit run ui/app.py             # UI (terminal khác), mở http://localhost:8501
python -m pytest tests/unit -q       # Không cần DB
```

Lệnh ingest file, manifest và kiểm thử PostgreSQL nằm trong
[docs/INGESTION.md](docs/INGESTION.md).

Chạy demo UI không cần DB hay API key (service giả đọc `tests/fixtures/contract/`):

```bash
USE_FAKES=1 uvicorn src.api.main:app --reload     # Windows PowerShell: $env:USE_FAKES=1
streamlit run ui/app.py
```

UI có 3 tab: **Hỏi đáp** (chat + trạng thái trả lời + nguồn dẫn và bằng chứng), **So sánh truy xuất** (BM25 | Dense | RRF cạnh nhau), **Tài liệu** (upload + danh sách). Bộ lọc mẫu xe/đời xe trong **Tùy chọn** hiện chỉ có tác dụng ở chế độ `USE_FAKES=1`; retriever thật mới lọc theo tài liệu. Quyết định stack UI: [ADR-0002](docs/adr/0002-ui-streamlit.md).
