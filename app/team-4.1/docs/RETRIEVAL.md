# Retrieval

[README](../README.md) · [Quickstart](QUICKSTART.md) · [Data contract](DATA-CONTRACT.md)

Dành cho Generation, UI và API: gọi retrieval, đọc kết quả, giới hạn hiện tại. Cần đã tạo dữ liệu theo [Quickstart](QUICKSTART.md).

## Luồng dữ liệu

```text
scripts.ingest      → bảng documents, chunks + data/team-4.1/processed/ (chunks.jsonl, snapshot.json)
scripts.build_index → embed chunk của snapshot vào bảng chunk_embeddings (pgvector)
load_retrievers()   → chỉ đọc: BM25 dựng trong RAM từ chunks.jsonl; dense đọc pgvector; hybrid_rrf ghép hai bên
```

Thứ tự bắt buộc: `ingest → build_index → ask / run_retrieval / API`. Vector chỉ lưu ở pgvector ([ADR 0003](adr/0003-pgvector-only.md)); `load_retrievers` không embed chunk và không ghi DB.

Retrieval luôn làm việc trên **một snapshot**: BM25 và dense dùng cùng bộ chunk trong `snapshot.json`. Khi load dense, vector trong DB phải khớp đúng chunk của snapshot: thiếu → lỗi "chạy scripts.build_index"; thừa (đã build snapshot mới hơn) → lỗi "export lại snapshot". Ingest thêm tài liệu thì `scripts.ingest` tự export lại snapshot; chạy `build_index` rồi khởi tạo lại retriever.

## Gọi từ code

[`load_retrievers`](../src/retrieval/factory.py) dựng sẵn cả ba method theo `configs/base.yaml` và `.env`:

```python
from src.core.config import get_settings
from src.retrieval.factory import load_retrievers

with load_retrievers(get_settings()) as retrievers:
    results = retrievers["hybrid_rrf"].search("Áp suất lốp bao nhiêu kPa?", top_k=5)
```

- App chạy lâu (API): gọi `load_retrievers` một lần lúc khởi động, `retrievers.close()` lúc tắt; không dựng lại mỗi request.
- `retrievers.snapshot_id`, `retrievers.config.top_k`: ghi kèm câu trả lời/log để truy lại kết quả.
- Chỉ cần BM25 (không DB, không API key): `load_retrievers(settings, methods=["bm25"])`. Dense / hybrid luôn cần `DATABASE_URL` và key embedding (để embed câu hỏi).
- Mọi lỗi API embedding/thiếu cấu hình là `RetrievalError` (`src.core.errors`).

Kiểm tra nhanh từ terminal: `python -m scripts.ask "câu hỏi" [--method bm25|dense|hybrid_rrf] [--top-k N]`.

## Kết quả: `RetrievedChunk`

Mỗi phần tử ([documents.py](../src/domain/documents.py)) gồm `rank` (1..n), `score`, `method` và `chunk`:

| Trường | Dùng để |
|---|---|
| `chunk.text` | Đưa vào prompt (đã chuẩn hóa NFC) |
| `chunk.doc_id`, `chunk.page_start`, `chunk.page_end` | Citation với PDF |
| `chunk.section_path` | Citation với Markdown (PDF thì rỗng) |
| `chunk.chunk_id` | Hiển thị raw chunk trên UI, debug |
| `chunk.doc_type`, `model`, `model_year`, `language` | Metadata tài liệu, hiển thị nguồn |

Cần lưu ý:

- **Số trang là thứ tự trang trong file PDF** (bắt đầu từ 1), không phải số in ở chân trang. Sách Theon lệch 6 trang; hiển thị citation theo số trang PDF để người dùng mở đúng chỗ.
- **`score` của `hybrid_rrf` là điểm RRF** (~0.016–0.033 với `rrf_k=60`), chỉ dùng để xếp hạng. Không dùng làm ngưỡng "đủ tin cậy để trả lời"; dense trả về cosine, BM25 trả điểm BM25, ba thang khác nhau.
- Dense (và vì thế hybrid) luôn trả đủ `top_k` nếu corpus đủ chunk, kể cả khi không chunk nào liên quan; BM25 chỉ trả chunk có từ khớp nên có thể ít hơn. Kết quả có chunk không có nghĩa là tài liệu có câu trả lời: quyết định `abstain` thuộc về Generation.

## Filter

```python
from src.domain.documents import SearchFilter

retrievers["hybrid_rrf"].search(q, top_k=5, filters=SearchFilter(doc_ids=["vinfast-theon-2021-manual-vi"]))
```

Lọc được theo `doc_ids`, `doc_type`, `model`, `model_year`, `language`, `vehicle_group`; `model` không phân biệt hoa thường và dấu cách (`VF 3`, `vf3`). Tài liệu không ghi `model` là tài liệu chung nên luôn được giữ; tài liệu thiếu `model_year` cũng được giữ.

## Giới hạn hiện tại

Thấy trên tài liệu Theon, sẽ cải thiện ở các tuần sau:

- Chunker `fixed` (pypdf): text đôi khi tách dấu tiếng Việt (`N ếu`, `s ự`), header và số trang lẫn vào đầu chunk, bảng thành dãy số liền nhau. Chunker `structured` (mặc định) xử lý ba lỗi này; `fixed` giữ để tái lập snapshot cũ.
