# Data contract — Team 4.1

[README app](../README.md) · [Spec](../SPEC.md) · [Evaluation](../../../docs/EVALUATION.md) · [Working agreements](../../../docs/WORKING-AGREEMENTS.md)

**Status:** `Draft` — chốt trong ngày 1 tuần 1. Sau khi merge, mọi thay đổi theo mục 8.

Mục đích: 5 người làm song song mà không chờ nhau. Mỗi module chỉ phụ thuộc vào **kiểu dữ liệu** và **interface** dưới đây, không phụ thuộc code của người khác. Trong lúc module upstream chưa xong, dùng fixture trong [tests/fixtures/contract/](../tests/fixtures/contract/).

Nguồn sự thật là code; tài liệu này giải thích code:

**Runtime hiện tại: 2.3.** Bổ sung `doc_type: vehicle_profile` cho manifest ứng viên
vinfastvn; không đổi cột DB hoặc tự cho phép nguồn này vào corpus khách hàng.
`SourceEntry`, resolver và bước [prepare_ingest](INGEST-PREPARATION.md) thống nhất
checksum của file ingest, metadata, tên model theo catalog và trạng thái bàn giao.

**Bổ sung trên nhánh `feat/team-4.1/w02-agents-tools`:** `Document/Chunk` giữ contract 2.2.
`ChatRequest` thêm session/request ID và tối đa sáu history message; response thêm snapshot,
steps, warnings và actions. Citation thêm `ref/kind/locator`, cho phép `doc_id/chunk_id=null`
đối với nguồn bảng/locator/catalog/request không phải chunk. Client phải kiểm tra `kind` trước
khi dùng chunk ID. Tool có bốn status và bốn error code riêng, không đổi chúng thành `no_data`.
Chi tiết schema và endpoint: [AGENT-TOOLS-IMPLEMENTATION](AGENT-TOOLS-IMPLEMENTATION.md#7-các-endpoint).

| File | Nội dung |
|---|---|
| [src/domain/documents.py](../src/domain/documents.py) | `Document`, `PageText`, `ParsedDocument`, `Chunk`, `SearchFilter`, `RetrievedChunk`, `evidence_unit()` |
| [src/domain/citations.py](../src/domain/citations.py) | `Citation`, `Answer`, `Usage`, `Behavior` |
| [src/domain/ports.py](../src/domain/ports.py) | Protocol: `Parser`, `Chunker`, `DocumentStore`, `Embedder`, `Indexer`, `Retriever`, `LLMClient` |
| [src/domain/evaluation.py](../src/domain/evaluation.py) | `EvalQuestion`, `Evidence`, `RunRecord` |
| [src/api/schemas/__init__.py](../src/api/schemas/__init__.py) | Request/response API v1 |

## 1. Phân công tuần 1 và ranh giới

Theo bảng luân phiên trong [WORKING-AGREEMENTS](../../../docs/WORKING-AGREEMENTS.md):

| Người | Vai trò | Sở hữu (implement) | Nhận vào | Giao ra | Làm song song bằng |
|---|---|---|---|---|---|
| A — Cuong | Ingestion | `ingestion/`, `storage/` (`PostgresDocumentStore`, migration bảng `documents`, `chunks`), manifest, `scripts/ingest.py` | File PDF/MD + `Document` | `list[Chunk]` đã lưu Supabase + `data/team-4.1/processed/chunks.jsonl` | Không phụ thuộc ai |
| B — Dung | Retrieval | `indexing/`, `retrieval/`, migration bảng `chunk_embeddings`, `Embedder` | `list[Chunk]` | `list[RetrievedChunk]`, run file eval | `fixtures/contract/chunks.jsonl` |
| C — Duong | Generation | `generation/`, prompt `answer.v2`, parse citation | `question` + `list[RetrievedChunk]` | `Answer` | `fixtures/contract/retrieved.json` |
| D — Huy | Evaluation | `evals/team-4.1/datasets/`, `scripts/run_eval.py`, metric | `EvalQuestion` + `RunRecord` | Recall@5, MRR@5, report | `fixtures/contract/run_sample.jsonl` |
| E — Minh | UI / tích hợp | `api/`, `ui/`, `core/config.py`, wiring trong `api/deps.py` | Schemas mục 5 | App chạy end-to-end | Service giả trả về fixture |

Quy tắc: không sửa file trong vùng sở hữu của người khác khi chưa báo; `src/domain/` là vùng chung, sửa theo mục 8.

## 2. Định danh

| ID | Định dạng | Ví dụ | Ai sinh |
|---|---|---|---|
| `doc_id` | kebab-case `[a-z0-9-]`, ≤80 ký tự: `<model>-<year>-<doc_type>-<lang>` | `vf8-2024-manual-vi` | A (từ manifest); upload: `upload-<sha256[:12]>` |
| `chunk_config_hash` | 8 ký tự hex đầu của sha256(JSON config chunker, sort keys) | `a1b2c3d4` | A |
| `chunk_id` | `{doc_id}#{chunk_config_hash}#{seq:05d}` | `vf8-2024-manual-vi#a1b2c3d4#00012` | A |
| `snapshot_id` | `snap-YYYYMMDD-<8 hex>` = sha256 của danh sách checksum tài liệu + config chunker | `snap-20261102-9f3e1a7b` | A |
| `qid` | `q-<task_group>-<NNN>` | `q-manual-001` | D |
| `trace_id` | UUID4 | — | E |

`chunk_id` phải **tất định**: cùng file + cùng config → cùng ID. Đổi chunk size thì `chunk_config_hash` đổi, chunk cũ và mới không đè nhau.

## 3. Dữ liệu ingestion (A → B)

### 3.1 `Document`

Khớp 1-1 với mục trong manifest của từng workflow (`sources.yaml`, `brochures.yaml`, `manuals.yaml`, `warranty_books.yaml`, `sales_policies.yaml`, `vinfastvn.yaml`). Trường bắt buộc: `doc_id`, `title`, `source_uri`, `format`, `doc_type`, `checksum_sha256`, `retrieved_at`. `doc_type` ∈ `manual | warranty_policy | sales_policy | price_list | spec_sheet | maintenance_schedule | faq | service_policy | vehicle_profile`. `effective_date` để `null` nếu nguồn không ghi — **không** điền ngày crawl. `vehicle_group` (contract 2.2) ∈ `CUV | SEDAN | SUV | MINICAR | E-BUS | MPV | VAN | PICKUP`, `null` nếu ngoài các nhóm này hoặc tài liệu chung.

### 3.2 `ParsedDocument` (đầu ra Parser)

- PDF: một `PageText` mỗi trang, `page` là **số trang vật lý 1-based** (trang đầu file = 1). Số in trên trang nếu khác thì để vào `page_label`.
- Markdown: một `PageText` mỗi heading cấp 1, `page = null`, `section_path = ["Heading 1", "Heading 2", ...]`.
- Text chuẩn hóa **Unicode NFC** (tiếng Việt dựng sẵn). Không lowercase, không bỏ dấu — tokenize là việc của Retrieval.
- `blocks` (optional, từ contract 2.1): `StructuredPDFParser` trả nội dung thành các `TextBlock`, gồm đoạn cùng đề mục hoặc một nhóm của bảng. `header` là ngữ cảnh (chương, đề mục, tiêu đề bảng), `rows` là các dòng tự đủ nghĩa. `PDFParser` và Markdown để rỗng.

### 3.3 `Chunk`

| Trường | Quy ước |
|---|---|
| `text` | Không rỗng, NFC |
| `page_start`, `page_end` | Có cả hai hoặc không có cả hai; chunk vắt qua trang thì `page_end > page_start` |
| `section_path` | Bắt buộc nếu không có trang |
| `doc_type`, `model`, `model_year`, `language` | Copy từ `Document` để filter không cần join |
| `chunker` | `fixed`, `structured`: text tài liệu (`structured` cắt theo `blocks`, mỗi chunk lặp lại `header`). `figure_vlm`: mô tả hình do AI sinh, xem mục 3.5 |

Ví dụ (1 dòng JSONL):

```json
{"chunk_id": "fx-vf8-2024-manual-vi#a1b2c3d4#00000", "doc_id": "fx-vf8-2024-manual-vi", "seq": 0, "text": "Đèn cảnh báo áp suất lốp sáng màu vàng khi ...", "page_start": 42, "page_end": 42, "section_path": ["An toàn", "Hệ thống giám sát áp suất lốp"], "chunker": "fixed", "chunk_config_hash": "a1b2c3d4", "doc_type": "manual", "model": "VF 8", "model_year": 2024, "language": "vi"}
```

### 3.4 Storage — Supabase (Postgres + pgvector)

Dùng Supabase ngay từ tuần 1. Kết nối qua `DATABASE_URL` (Session pooler) trong `.env`, theo [README](../README.md#setup-sẽ-hoàn-thiện-khi-có-code).

| Dữ liệu | Lưu ở | Owner |
|---|---|---|
| `documents`, `chunks` | Supabase, migration Alembic `0001` | A |
| `chunk_embeddings` (pgvector) | Supabase, migration Alembic `0002` | B |
| `figures` | Supabase, migration Alembic `0003` | A |
| `icons` | Supabase, migration Alembic `0004` | A |
| BM25 | RAM, build lại từ bảng `chunks` khi khởi động hoặc sau mỗi lần ingest | B |

Tên cột trùng tên trường Pydantic:

```sql
create extension if not exists vector;

create table documents (
  doc_id text primary key, title text not null, source_uri text not null,
  format text not null, doc_type text not null, brand text not null default 'VinFast',
  model text, model_year int, trim text, market text not null default 'VN',
  language text not null default 'vi', effective_date date, version text,
  checksum_sha256 char(64) not null unique, retrieved_at timestamptz not null,
  license_note text not null default ''
);

create table chunks (
  chunk_id text primary key,
  doc_id text not null references documents(doc_id) on delete cascade,
  seq int not null, text text not null, page_start int, page_end int,
  section_path text[] not null default '{}', chunker text not null,
  chunk_config_hash char(8) not null, doc_type text not null,
  model text, model_year int, language text not null,
  unique (doc_id, chunk_config_hash, seq)
);

create table chunk_embeddings (
  chunk_id text not null references chunks(chunk_id) on delete cascade,
  embedding_model text not null,
  embedding vector(1536) not null,    -- text-embedding-3-small; đổi model khác chiều cần migration mới
  primary key (chunk_id, embedding_model)
);
```

Dense search (B), cosine distance; tuần 1 quét toàn bảng, chưa cần index HNSW:

```sql
select c.*, 1 - (e.embedding <=> :query_vec) as score
from chunk_embeddings e join chunks c using (chunk_id)
where e.embedding_model = :model
order by e.embedding <=> :query_vec, c.chunk_id
limit :top_k;
```

Quy ước:

- A implement `PostgresDocumentStore` theo Protocol `DocumentStore` ([ports.py](../src/domain/ports.py)). Ingest một tài liệu ghi `documents` + `chunks` trong **một transaction**.
- Upload trùng `checksum_sha256` → `IngestResponse.status = "duplicate"`, không thêm chunk.
- `Indexer.index()` của B chạy sau khi A commit: ghi embedding và refresh BM25. Chunk đã có embedding cùng model thì bỏ qua (không gọi API embed lại).
- A vẫn export `data/team-4.1/processed/chunks.jsonl` (đã gitignore) để chạy eval và debug offline không cần DB.
- **Môi trường:** mỗi người dùng một Supabase project free riêng (hoặc `docker compose up -d`) khi phát triển, để không ghi đè dữ liệu của nhau. Project chung của team do E tạo, dùng cho tích hợp và demo; `DATABASE_URL` gửi riêng, không commit.
- Unit test không cần DB: dùng fixture JSONL. Test cần DB đặt trong `tests/integration/`.

### 3.5 `Figure` — hình trong PDF

Bật bằng `ingestion.figures.enabled` trong `configs/*.yaml`. Một `Figure` tách nội dung nguồn khỏi phần AI sinh:

| Trường | Nguồn | Quy ước |
|---|---|---|
| `figure_id` | Code | `<doc_id>#fig-<trang PDF 3 chữ số>-<thứ tự 2 chữ số>` |
| `bbox`, `pdf_page` | Code | Point PDF, số trang vật lý |
| `image_path` | Code | PNG gốc, tương đối với `DATA_DIR`, không commit |
| `callouts` | Nội dung nguồn | Nhãn trong hình ghép với dòng `X. ...` bằng code, không qua LLM |
| `callout_issues` | Code | Nhãn thiếu chú giải, nhãn trùng, nhãn VLM thêm hoặc bỏ sót |
| `description` | **AI sinh** | Mô tả, vị trí và hình dáng theo nhãn, chữ trong hình. Không phải nguồn đã xác minh |
| `status` | Người duyệt | `draft → approved / rejected → published` (SPEC mục 6) |

Mỗi hình tạo một chunk `chunker="figure_vlm"`, dòng đầu là `[Mô tả do AI sinh, chưa xác minh]`, kèm `figure_id` để tra ngược ảnh. Không trộn mô tả vào chunk `fixed`. Prompt `answer.v3` chỉ cho dùng chunk này để nhận ra hình, không làm căn cứ cho ý nghĩa đèn, thông số, quy trình.

`Icon` là từ điển biểu tượng, trích từ bảng trong tài liệu, không qua VLM và không tạo chunk vì chữ của bảng đã có trong chunk `fixed`:

| Trường | Quy ước |
|---|---|
| `icon_id` | `<doc_id>#icon-<4 ký tự đầu của perceptual hash>` |
| `name_vi`, `description_vi` | Nội dung nguồn, lấy từ các ô cùng hàng; bảng hai cột lấy tên từ dòng `X. ...` ngay trên bảng |
| `image_path` | PNG cắt từ ô bảng, tương đối với `DATA_DIR/processed` |
| `occurrences` | Các lần xuất hiện đã gộp bằng perceptual hash |
| `callout_refs` | Nhãn chỉ thị khớp tên trong hình, ví dụ HMI |

Icon không có tên bị bỏ, vì không có căn cứ từ nguồn. Bảng `icons` được ghi lại trọn vẹn mỗi lần ingest.

Bảng `figures` cũng là cache VLM theo `image_sha256 + prompt_version + vlm_model`, nên ingest lại ra đúng chunk cũ. Đổi prompt hoặc model thì ra `chunk_config_hash` mới.

## 4. Retrieval (B → C, E, D)

Interface `Retriever.search(query, top_k=5, filters=None) -> list[RetrievedChunk]`; ba implement: `bm25`, `dense`, `hybrid_rrf`.

- `rank` 1-based, liên tục, không trùng `chunk_id`; `score` càng cao càng liên quan.
- Hòa điểm → sắp theo `chunk_id` tăng dần (kết quả tất định).
- RRF: `score = Σ 1 / (rrf_k + rank_m)` qua các method, `rrf_k = 60` (từ `configs/base.yaml`), mỗi method lấy top 50 trước khi fusion.
- `SearchFilter`: `doc_ids`, `doc_type`, `model`, `model_year`, `language`, `vehicle_group` đều có hiệu lực, xử lý ở `src/retrieval/filters.py`. Tài liệu không ghi `model` được xem là dùng chung và luôn được giữ; tài liệu thiếu `model_year` cũng được giữ; tài liệu có `model` mà thiếu `vehicle_group` không lọt qua bộ lọc nhóm. Lọc metadata mà retriever không có danh mục tài liệu thì raise `RetrievalError`, không bỏ qua.
- Embedding: `Embedder` dùng chung cho index và query; index ghi kèm `embedding_model`, không trộn vector của hai model.
- Model tuần 1: OpenAI `text-embedding-3-small`, 1536 chiều (không truyền tham số `dimensions`), `dim = 1536`. Query và chunk dùng cùng model, embed theo batch, text đưa vào giữ nguyên NFC.

## 5. Generation (C → E)

Đầu vào: `question: str`, `context: list[RetrievedChunk]` (tối đa `max_context_chunks = 5`). Đầu ra: `Answer`.

Format context đưa vào prompt [answer.v2](../configs/prompts/answer.v2.md) — đánh số theo thứ tự `context`:

```text
[1] (vf8-2024-manual-vi, trang 42, An toàn > Hệ thống giám sát áp suất lốp)
<chunk.text>

[2] ...
```

- LLM trích dẫn bằng marker `[n]`. C parse marker → `Citation(marker=n, chunk_id=context[n-1].chunk.chunk_id, ...)`; marker ngoài khoảng 1..len(context) bị loại và ghi warning.
- `quote`: ≤300 ký tự, lấy từ `chunk.text` (không lấy từ LLM).
- `behavior`: `clarify` nếu output bắt đầu `CLARIFY:`, `abstain` nếu bắt đầu `ABSTAIN:` hoặc `context` rỗng, còn lại `answer`. Câu `answer` mà không có citation hợp lệ → chuyển `abstain`.
- `prompt_version` = tên file prompt không đuôi (`answer.v2`); `llm_model` = model thật đã gọi.

## 6. API v1 (E ↔ UI, gọi A/B/C qua `api/deps.py`)

Prefix `/api/v1`. Mọi lỗi trả HTTP 4xx/5xx với body `ErrorResponse`: `{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Request | Response |
|---|---|---|---|
| `POST` | `/ingest` | multipart: `file` (.pdf/.md) + form `IngestMetadata` | `IngestResponse` (`indexed` / `duplicate` theo checksum / `failed`) |
| `GET` | `/documents` | — | `list[DocumentSummary]` |
| `POST` | `/search` | `SearchRequest` (mặc định cả 3 method) | `SearchResponse`: kết quả **riêng** từng method → UI hiển thị raw chunks, rank, score, method |
| `POST` | `/agent/chat` | `AgentChatRequest` (tối đa 12 history message) | `AgentChatResponse` = `Answer` + session/request ID, `figures`, `steps` |
| `GET` | `/health` | — | `{"status": "ok"}` |

Mã lỗi: `validation_error` (422), `unsupported_format` (415), `not_found` (404), `llm_error` / `retrieval_error` (502), `internal` (500).

## 7. Evaluation (D, nhận run file từ B)

### 7.1 Dataset — `evals/team-4.1/datasets/<snapshot_id>.jsonl`

Mỗi dòng là một `EvalQuestion`:

```json
{"id": "q-manual-001", "question": "Đèn cảnh báo áp suất lốp màu vàng nghĩa là gì?", "task_group": "manual", "snapshot_id": "snap-20261102-9f3e1a7b", "expected_behavior": "answer", "reference_answer": "Áp suất ít nhất một lốp thấp hơn mức khuyến nghị ...", "rubric": ["Nêu ý nghĩa đèn", "Nêu việc cần làm"], "evidence": [{"doc_id": "vf8-2024-manual-vi", "page": 42, "quote": "Đèn cảnh báo áp suất lốp ..."}], "split": "dev", "labeler": "D", "reviewer": "B"}
```

### 7.2 Đơn vị bằng chứng

Ground truth gán theo **vị trí nguồn ổn định**, không theo chunk: `doc_id@p<trang>` (PDF) hoặc `doc_id@s<slug heading cấp 1>` (Markdown) — hàm `evidence_unit()`. Một chunk bao phủ các unit trong `Chunk.evidence_units()`. Đổi chunk size không làm hỏng nhãn.

- `Rq` = tập unit của `evidence`. `Tq` = hợp các unit của top-5 chunk.
- `Recall@5 = |Rq ∩ Tq| / |Rq|`; `RR@5 = 1/r`, r là rank chunk đầu tiên chứa unit thuộc `Rq`.
- Câu `abstain` (evidence rỗng) không tính vào Recall/MRR, chấm riêng tỷ lệ báo thiếu dữ liệu.

### 7.3 Run file — `evals/team-4.1/results/runs/<snapshot_id>__<method>__<config_hash>.jsonl`

B ghi, D đọc; mỗi dòng một `RunRecord` (`qid`, `method`, `snapshot_id`, `config_hash`, `hits[rank, chunk_id, doc_id, score, evidence_units]`, `latency_ms`). Nhờ `evidence_units` có sẵn trong hit, script metric của D không cần truy cập DB.

Kết quả tổng hợp ghi kèm commit, file config và `snapshot_id` tại `evals/team-4.1/results/`.

## 8. Thay đổi contract

- Phiên bản: `CONTRACT_VERSION` trong `src/domain/documents.py`.
- **Không phá vỡ** (thêm trường optional, thêm enum value): bump minor, PR cần 1 reviewer là consumer bị ảnh hưởng.
- **Phá vỡ** (đổi tên/xóa trường, đổi định dạng ID, đổi ngữ nghĩa rank/score): bump major, báo cả nhóm, PR cần approval của mọi owner bị ảnh hưởng, cập nhật fixture trong cùng PR.
- Không ai tự thêm trường vào model domain trong PR tính năng; tách PR contract riêng.

## 9. Mốc tích hợp tuần 1

| Ngày | Mốc |
|---|---|
| 1 | Merge contract này + fixture. Mỗi người tạo Supabase project riêng, bật `vector`. E tạo project chung. A + B merge migration `0001`, `0002`. Mỗi người mở branch `feat/team-4.1/w01-<module>` |
| 2 | A: ingest được ≥1 PDF + 1 MD thật → `chunks.jsonl`. B: BM25 chạy trên fixture. C: prompt + parse citation trên fixture. D: ≥10 câu nháp. E: API trả fixture, UI gọi được |
| 3 | B chuyển sang `chunks.jsonl` thật; dense + RRF; ghi run file. D chạy metric trên run file thật |
| 4 | E nối A→B→C qua `deps.py`; end-to-end upload → hỏi → citation. Chạy eval baseline, chọn ≥3 failure case |
| 5 | Chạy lại từ README trên máy sạch, báo cáo, slides |
