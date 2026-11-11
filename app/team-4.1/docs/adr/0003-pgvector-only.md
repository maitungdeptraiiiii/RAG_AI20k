# ADR 0003: Chỉ dùng pgvector để lưu vector, load retriever không có side effect

- Ngày: 2026-11-09
- Status: Accepted (đã có code)
- Owner và reviewer: chủ dự án (Dung34); reviewer: chưa điền

## Context

Tuần 1 có hai nơi lưu vector: file `.npz` (`InMemoryVectorStore`) và pgvector (`PgVectorStore`). Hệ quả:

- Protocol `VectorStore` có 7 method, trong đó `PgVectorStore.update_chunks` là method rỗng.
- `load_retrievers` có thể gọi API embed và ghi DB, trùng việc với `scripts.build_index`.
- `run_retrieval` mặc định dùng file, còn `ask` mặc định dùng pg, nên cùng một câu hỏi có thể đọc hai bộ vector khác nhau.

Chi tiết: [REFACTOR-ROADMAP Phase 3](../REFACTOR-ROADMAP.md#phase-3--luồng-một-chiều-một-backend-vector). Snapshot và rollback ([ADR 0005](0005-versioning-and-validity.md)) cần vector nằm cùng DB với chunk.

## Alternatives and trade-offs

| Lựa chọn | Ưu | Nhược |
|---|---|---|
| Giữ cả hai backend | Chạy dense không cần DB | Hai nguồn sự thật; code và test gấp đôi; vẫn cần API key để embed câu hỏi nên file store không thật sự offline |
| Chỉ file `.npz` | Không cần DB | Không đi cùng snapshot, transaction, rollback trong Postgres |
| **Chỉ pgvector, load chỉ đọc** | Một nguồn vector; cùng DB với chunk và snapshot; load không tốn API | Dense luôn cần `DATABASE_URL`; phải chạy `build_index` trước |

## Decision and evidence

1. Xóa `InMemoryVectorStore`, Protocol `VectorStore`, các method `retain`, `update_chunks`, `save`, `load`, và tùy chọn `--vector-store` / `--embeddings-cache` trong `ask` và `run_retrieval`. Unit test dùng `FakeVectorStore` trong `tests/unit/fakes.py`.
2. `scripts.build_index` embed chunk của **snapshot** đã export, không đọc chunk trong DB. Thứ tự bắt buộc là `ingest → build_index → ask / run_retrieval / API`. Upload qua API (`RealIngestService`) tự embed chunk mới trước khi reload retriever, đóng vai trò `build_index` cho đường ghi đó.
3. `load_retrievers` chỉ đọc. Khi load dense, nó kiểm tra vector trong DB khớp đúng chunk của snapshot:
   - thiếu vector → `RetrievalError("chạy scripts.build_index")`;
   - thừa vector → `RetrievalError("export lại snapshot")`.

   Chỉ BM25 thì không cần DB.
4. Đã giữ lại:
   - `PgVectorStore.get_chunks`: indexer cần nó để embed lại chunk đổi nội dung.
   - `delete_doc`: thuộc Protocol `Indexer`, sẽ xử lý ở Phase 4.
5. Kiểm chứng:
   - `ruff check .` sạch; `pytest tests/unit` pass.
   - `tests/integration/test_pg_vector_store.py` đã được viết lại cho luồng mới: chưa build_index thì lỗi và không gọi embed; build hai lần chỉ embed một lần; load chỉ embed câu hỏi; snapshot cũ báo thừa vector.
   - Integration (`test_pg_vector_store.py`, `test_smoke_ingest_retrieval.py`): 9 passed trên Postgres local, 2026-11-09.

## Consequences, limitations and review triggers

- Demo và eval dense cần Postgres. Không có DB thì dùng `--method bm25`.
- Sau mỗi lần ingest phải chạy `build_index`; API khởi động sẽ báo lỗi rõ ràng nếu quên.
- Review lại nếu số chunk vượt mức pgvector quét tuần tự còn nhanh (cần index HNSW/IVFFlat), hoặc nếu cần chạy dense hoàn toàn offline.
