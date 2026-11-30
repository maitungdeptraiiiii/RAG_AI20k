# Quickstart

[README](../README.md) · [Retrieval](RETRIEVAL.md) · [Ingestion](INGESTION.md) · [Eval](../../../evals/team-4.1/README.md)

Dựng môi trường local và tạo **cùng một snapshot dữ liệu mẫu** cho cả team. Làm xong, máy nào cũng có:

| | |
|---|---|
| Tài liệu | Sách hướng dẫn sử dụng xe máy điện VinFast Theon (PDF 78 trang), khai báo trong [`sample.yaml`](../../../data/team-4.1/manifest/sample.yaml) |
| `snapshot_id` | Bắt đầu bằng `snap-20261102-`; phần sau khác giữa các máy vì mô tả hình do VLM sinh |
| Chunk | 171 (127 text, 44 mô tả hình), có embedding `openai/text-embedding-3-small` |

Cần đúng snapshot tuần 1 (`snap-20261102-e41ee057`, 127 chunk): đặt `ingestion.figures.enabled: false` trong `configs/base.yaml` trước khi ingest, không cần `LLM_API_KEY`.

Mọi lệnh chạy từ `app/team-4.1/`.

## 1. Cài đặt

Cần Python 3.11, Docker (Docker Desktop trên Windows/macOS) và OpenRouter API key.

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                   # Windows: copy .env.example .env
```

Trong `.env`: dùng dòng `DATABASE_URL` local (`...@localhost:5432/carassist`) thay cho dòng Supabase, điền `OPENROUTER_API_KEY`, `LLM_MODEL` và `LLM_API_KEY` (ingest gọi VLM để mô tả hình trong PDF).

```bash
docker compose up -d                   # Postgres + pgvector; chạy lại mỗi lần bật máy
python -m alembic upgrade head
```

## 2. Tạo dữ liệu mẫu

```bash
python -m scripts.download_sources --manifest ../../data/team-4.1/manifest/sample.yaml
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sample.yaml
python -m scripts.build_index
```

`download_sources` tải PDF vào `raw/manuals/pdf/` và kiểm tra checksum.
`ingest` đọc file local, kiểm tra checksum, chunk, ghi DB và export snapshot ra
`data/team-4.1/processed/`; in ra `"num_chunks": 171` và `snapshot_id`. Hai cảnh báo
`Empty source unit 2/6` là trang ảnh, bình thường. Ingestion không tải mạng; tùy chọn
`--fetch` đã bỏ.

`build_index` embed chunk của snapshot vừa export vào pgvector; in ra `<snapshot_id>: 171/171 chunk có vector`. Phải chạy sau mỗi lần `ingest`: `ask` và `run_retrieval` chỉ đọc vector, không tự embed.

Chạy lại các lệnh không tạo dữ liệu trùng; file PDF hợp lệ được giữ nguyên và
không gọi API embed lại.

## 3. Kiểm tra

```bash
python -m scripts.ask "Khởi động xe bằng chìa khóa thông minh như thế nào?"
```

Thấy danh sách chunk kèm số trang (có trang 35) là xong. Điền `LLM_*` trong `.env` rồi thêm `--answer` để xem câu trả lời có citation ([docs/GENERATION.md](GENERATION.md)).

## Tiếp theo

- Generation, UI, API: [docs/RETRIEVAL.md](RETRIEVAL.md): gọi retrieval từ code, trường dùng cho citation, giới hạn hiện tại.
- UI, API, Eval: [docs/GENERATION.md](GENERATION.md): cấu hình LLM, gọi `answer_question`, quy tắc `behavior`.
- Eval: [evals/team-4.1/README.md](../../../evals/team-4.1/README.md): định dạng câu hỏi, quy tắc gán nhãn, run file.
- Thêm tài liệu khác: [docs/INGESTION.md](INGESTION.md).

## Lỗi thường gặp

| Thông báo | Cách xử lý |
|---|---|
| `connection refused` / `Database operation failed` | `docker compose up -d`; kiểm tra `DATABASE_URL` trỏ localhost |
| `relation "chunk_embeddings" does not exist` | `python -m alembic upgrade head` |
| `cần OPENROUTER_API_KEY trong .env` | Điền key; hoặc thử `python -m scripts.ask "..." --method bm25` |
| `cần LLM_MODEL` / `cần LLM_API_KEY trong .env` | Điền `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` ([GENERATION](GENERATION.md)) |
| `không đọc được snapshot` | Chạy lại bước 2 |
| `N chunk của snapshot … chưa có vector` | `python -m scripts.build_index` |
| `DB có N chunk đã embed ngoài snapshot` | Snapshot đang đọc cũ hơn vector trong DB: `python -m scripts.ingest --export-only` rồi `python -m scripts.build_index` |
| `Downloaded checksum mismatch` | File trên website VinFast đã đổi; báo owner Ingestion cập nhật `sample.yaml` |

> **Integration test chỉ chạy trên Postgres local.** Đặt `TEST_DATABASE_URL` trỏ tới Supabase Session pooler sẽ khiến test chạy thẳng trên schema `public` và xóa bảng, vì pooler bỏ qua `search_path`.
