# Đợt 3 — Vector khóa theo nội dung, chỉ dense + đồ thị cho hỏi đáp luật, chuẩn bị rồi mới chuyển — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Đường hỏi đáp luật chỉ dùng dense (vector) + đồ thị, không còn BM25; vector khóa theo nội dung nên đổi luật chỉ tốn embedding cho phần mới; đồ thị chỉ ghi phần bị ảnh hưởng; runtime của bản nháp được dựng và kiểm TRƯỚC khi công bố; mọi snapshot đã phát hành còn đọc lại được (nén).

**Architecture:** `VectorIndex` nhận `key_fn` (khóa điểm = `uuid5(model, task, sha256(index_text))`) và lưu ở `legal/vector-v2`; `VersionedIndex` chỉ còn dense, mở rộng khóa nội dung → `chunk_id` qua ánh xạ của runtime. Cổng `apply_change` gọi hook `ctx.prepare_index(snapshot_id)` sau khi dựng bản nháp, trước cổng truy xuất (22 câu chạy trên dense của bản nháp); manifest `legal/manifests/<snapshot_id>.json` kiểm trước khi công bố; `WriteWorker` dùng lại runtime đã chuẩn bị. Lỗi dense ⇒ giữ runtime cũ, đánh dấu `degraded`, tự thử lại; không có chế độ BM25 thay thế. Đồ thị: dựng đầy đủ bằng Python (nguồn sự thật) nhưng ghi vào Neo4j theo dấu vân tay nút/cạnh so với build cha (sao chép phía máy chủ phần không đổi).

**Tech Stack:** Python 3.12, Qdrant local, Neo4j (chỉ qua `LegalGraphStore`), SQLite, pytest, `HashEmbedder`. Chạy test từ `app/team-4.2`: `.venv/Scripts/python.exe -m pytest <file> -q`. KHÔNG chạy cả bộ test (RAM/đĩa hẹp), KHÔNG embedding thật, KHÔNG khởi động server.

**Spec:** `docs/superpowers/specs/2026-12-01-user-admin-law-update-design.md` §3 và §4 Đợt 3, **đã điều chỉnh** theo người dùng (bên dưới; điều chỉnh đè spec khi mâu thuẫn). Nối tiếp `2026-12-01-user-admin-phase2-gateway.md` (ledger: `.superpowers/sdd/2026-12-01-user-admin-phase2-gateway/progress.md`).

## Global Constraints

- Điều chỉnh của người dùng (ĐÈ spec): (1) KHÔNG dựng lại BM25 trong Đợt 3; (2) vector và đồ thị chỉ dựng lại phần bị ảnh hưởng; (3) BỎ BM25 khỏi đường hỏi đáp luật (chỉ dense + đồ thị) — manifest chỉ kiểm dense phủ 100%, không kiểm số BM25; (4) lưu trữ (gzip) snapshot bị release cũ ghim, vẫn đọc lại được; (5) đo chi phí chỉ bằng `HashEmbedder`.
- Khóa điểm vector: `uuid5(NS, f"{model_id}\x00{task}\x00{sha256(index_text)}")`, `task = "retrieval.passage"`; thư mục `legal/vector-v2` (cạnh `legal/vector` cũ — KHÔNG xóa thư mục cũ trong đợt này); `meta.json` ghi `{embed_model, dim}` như cũ.
- BM25 chỉ được gỡ khỏi đường LUẬT: `VersionedIndex` (`src/rag/temporal/index.py`), `run_probes` (`src/rag/watch/gates.py`), `agent/temporal.py` (arm bm25 của luật), nhãn `retrieval` ở `ui/server.py`. KHÔNG sửa `BM25Index`, `HybridRetriever`, pipeline tài liệu/hợp đồng, và `document_search(pipeline.retriever, legacy_map)` (tìm trong tài liệu thường qua pipeline chính, không phải kho luật có phiên bản; còn BM25 ở đó là có chủ đích).
- Dense lỗi (mở Qdrant, embed, kiểm manifest) ⇒ KHÔNG dựng chỉ mục BM25 thay thế; giữ runtime cũ, `status = degraded`, tự thử lại (backoff). Chưa có runtime nào ⇒ `get()` là `None` như hiện nay.
- Con trỏ `RELEASE` là phiên bản phục vụ duy nhất (đã xong ở fix wave `219aa15`): không làm lại phần chat/holder đọc RELEASE; chỉ nối thêm khi thiếu (Task 8).
- Ngày hiệu lực không xác định KHÔNG rơi về 1900-01-01 khi tìm: khớp mọi ngày lịch sử là sai.
- Không thêm regex/heuristic mới. Chuỗi người dùng thấy: tiếng Việt có dấu. Không khóa API / `.env` trong file nào. Không push/merge.
- Test lẻ: `.venv/Scripts/python.exe -m pytest <files> -q`. Lỗi có sẵn, bỏ qua: `tests/test_pii_boundaries`, `test_conversation`, `test_answer_presentation`, `test_dated_agent_e2e`, `test_warehouse_migration`.
- Commit tiếng Việt `feat(team-4.2): ...` kết thúc bằng `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Embedding/Qdrant lỗi giữa chừng khi chuẩn bị bản nháp: bản nháp KHÔNG được công bố, runtime cũ vẫn phục vụ, trạng thái `degraded`, và KHÔNG có đường nào hạ xuống BM25 (Task 3, 7, 8).
2. Văn bản một Điều không đổi nhưng `chunk_id` đổi (build lại tài liệu): dùng lại điểm vector, `embed` được gọi đúng số chunk MỚI (Task 1, 4, 11).
3. Hai phiên bản Điều cùng nội dung chữ (cùng khóa nội dung, khác khoảng hiệu lực): tìm theo ngày D trả đúng phiên bản có hiệu lực, không trả cả hai, không mất cả hai (Task 2).
4. Phiên bản không rõ ngày bắt đầu: hỏi "tại ngày" quá khứ không trả nó; hỏi ngày hiện tại vẫn thấy, kèm `needs_review` (Task 5).
5. Snapshot cũ đã nén: "luật tại ngày D" và rollback vẫn chạy; archive hỏng thì KHÔNG xóa thư mục gốc; snapshot đang phục vụ / đang lease không bị nén (Task 10).
6. Tiến trình chết giữa chuẩn bị và công bố: điểm vector mồ côi vô hại (khóa theo nội dung), lần sau dùng lại; `CURRENT`/`RELEASE` không đổi (Task 7).

## Cấu trúc file

| File | Việc |
|---|---|
| `src/rag/index/content_key.py` (mới) | `content_key`, `PASSAGE_TASK` |
| `src/rag/index/vector_index.py` | `VectorIndex(key_fn=...)`; `QdrantVectorStore` lưu payload `key` |
| `src/rag/temporal/index.py` | `VersionedIndex` chỉ dense, ánh xạ khóa → chunk, `KeyExpandingArm` |
| `src/rag/temporal/wiring.py` | `legal_vector_dir` → `vector-v2`, `make_versioned_index` bắt buộc dense |
| `src/rag/index/manifest.py` (mới) | `build_manifest`, `write_manifest`, `verify_manifest` |
| `src/rag/watch/gates.py`, `gateway.py`, `__init__.py` | probes chạy dense, `ctx.prepare_index`, kiểm manifest |
| `src/rag/agent/temporal.py` | bỏ arm BM25 của luật |
| `src/rag/legal/service.py`, `builder.py`, `chunks.py` | build_id có nội dung thao tác; ngày bắt đầu không rõ |
| `ui/server.py`, `ui/legal_runtime.py`, `ui/legal_api.py` | runtime chỉ dense, `degraded` + tự thử lại, bỏ nâng cấp BM25→Dense |
| `src/rag/legal/graph/{build,neo4j_store,service}.py` | dấu vân tay + publish delta |
| `src/rag/legal/snapshots.py` | nén snapshot bị release ghim |
| `src/rag/index/vector_v2.py` (mới) | CLI điền `vector-v2` từ cache, ước lượng chi phí |

---

### Task 1: Điểm vector khóa theo nội dung

**Files:**
- Create: `src/rag/index/content_key.py`
- Modify: `src/rag/index/vector_index.py` (`VectorIndex.__init__/build/search`, `QdrantVectorStore`), `src/rag/index/embedder.py` (không đổi hành vi; chỉ đọc `model_id`)
- Test: `tests/test_vector_content_key.py`

**Interfaces:**
- Produces:
  - `PASSAGE_TASK = "retrieval.passage"`; `content_key(embedder: Embedder, text: str) -> str` (UUID5 dạng chuỗi, tất định theo `(embedder.model_id, PASSAGE_TASK, sha256(NFC text))`).
  - `VectorIndex(embedder, store=None, *, meta_path=None, batch_size=256, key_fn: Callable[[Chunk], str] | None = None)`. Có `key_fn`: `build(chunks)` khử trùng theo KHÓA (nhiều chunk cùng khóa chỉ embed một lần), `has/upsert` dùng khóa, `search` trả `Hit(chunk_id=<khóa>, ...)`. Không có `key_fn`: hành vi cũ nguyên vẹn (chunk_id).
  - `VectorIndex.keys_present(keys: Sequence[str]) -> set[str]` (dùng cho manifest/độ phủ).
  - `QdrantVectorStore.point_id(key)` vẫn `uuid5(_POINT_NS, key)`; payload `{"chunk_id": key}` giữ tên cũ để `has/query` không đổi (khóa nội dung đóng vai "id" của store).

- [ ] **Step 1: Viết test đỏ** — `test_content_key_ignores_chunk_id`: hai `Chunk` khác `chunk_id`, cùng `index_text` ⇒ cùng `content_key`; khác text hoặc khác `HashEmbedder(model_id=...)` ⇒ khác khóa. `test_build_embeds_each_unique_text_once`: bọc `HashEmbedder` đếm số text truyền vào `embed`; build 5 chunk (3 text duy nhất) ⇒ đếm = 3, `len(index) == 3`. `test_rebuild_with_new_chunk_ids_embeds_nothing`: build, rồi build lại cùng text với `chunk_id` mới ⇒ `build()` trả `0`, đếm không tăng. `test_search_returns_keys`: `search(q, 3)` trả `Hit.chunk_id` là các khóa nội dung.
- [ ] **Step 2: Chạy, thấy đỏ** — `.venv/Scripts/python.exe -m pytest tests/test_vector_content_key.py -q` → FAIL (không có `content_key`).
- [ ] **Step 3: Cài `content_key.py` và `key_fn` trong `VectorIndex`**; chuẩn hóa NFC bằng `rag.schema.nfc`, băm sha256 của `chunk.index_text` (khớp đúng văn bản mà embedder nhận).
- [ ] **Step 4: Chạy test mới + `tests/test_vector_index.py` (nếu có; tìm bằng `ls tests | grep -i vector`) xanh.**
- [ ] **Step 5: Commit** — `feat(team-4.2): điểm vector khóa theo nội dung (uuid5 model, task, sha256 văn bản)`.

---

### Task 2: `VersionedIndex` chỉ dense, mở rộng khóa → chunk (gỡ BM25 khỏi chỉ mục luật)

**Files:**
- Modify: `src/rag/temporal/index.py` (bỏ `BM25Index`, `_State.bm25`, nhánh RRF đơn giản dùng bm25, `ValidityFilteredArm` bm25), `src/rag/temporal/wiring.py`
- Test: `tests/test_temporal_index.py` (sửa theo dense), `tests/test_temporal_hybrid.py` (sửa), `tests/test_law_path_no_bm25.py` (mới, hoàn thiện ở Task 3)

**Interfaces:**
- Consumes: `VectorIndex(key_fn=...)`, `content_key` (Task 1).
- Produces:
  - `VersionedIndex(store, embedder=None, *, retriever_factory=None, vector_dir=None, dense=None, snapshot_id=None)`; thiếu cả `embedder` lẫn `dense` ⇒ `ValueError("Chỉ mục luật cần embedder (không còn BM25)")`. `build() -> int` (số chunk) chỉ embed khóa chưa có; KHÔNG tạo `BM25Index`.
  - `_State(chunks, builds, skipped, dense, rows, by_key: dict[str, tuple[str, ...]])` (`by_key`: khóa nội dung → các `chunk_id` của riêng runtime này); `has_dense` luôn `True` sau `build()`.
  - `KeyExpandingArm(inner, by_key, allowed, arm="dense")` (thay `ValidityFilteredArm` cho luật): chấm toàn bộ điểm của `inner`, mở mỗi khóa thành các `chunk_id` ∈ `allowed` (cùng điểm), đánh lại rank. `ValidityFilteredArm` giữ nguyên (agent/test khác còn dùng), nhưng `VersionedIndex` không dùng nữa.
  - `search_traced`: luôn `retriever.retrieve(query, k, arms=("dense",))` qua HybridRetriever với arm bm25 là `_EmptyArm`; không có `retriever_factory` ⇒ xếp theo điểm dense thuần.
  - `wiring.legal_vector_dir(settings) -> settings.data_dir / "legal" / "vector-v2"`; `make_versioned_index(...)` truyền `dense` đã gắn `key_fn=lambda c: content_key(embedder, c.index_text)`; `wiring.open_legal_dense(settings) -> VectorIndex` (mở `vector-v2` với `key_fn`) để server và CLI dùng chung.

- [ ] **Step 1: Test đỏ** — trong `test_temporal_index.py`: `test_two_versions_same_text_filtered_by_day` (Review Focus 3: hai phiên bản cùng chữ khác `valid_from/valid_to`; `search(day=D1)` chỉ trả phiên bản của D1; `D2` chỉ phiên bản D2; cả hai cùng `by_key`); `test_chunk_ids_change_vectors_reused` (build, sửa `build_id` kéo theo `chunk_id` mới nhưng text y nguyên, `build()` lần hai embed 0 text); `test_no_embedder_raises`; `test_search_respects_validity_before_ranking` (giữ ý tưởng cũ với HashEmbedder).
- [ ] **Step 2: Chạy → đỏ** — `.venv/Scripts/python.exe -m pytest tests/test_temporal_index.py -q`.
- [ ] **Step 3: Sửa `index.py`/`wiring.py` theo Interfaces.** Đọc toàn bộ nơi dùng `_State.bm25`/`.bm25` của `VersionedIndex`: `grep -rn "\.bm25\|has_dense" src ui scripts tests` và liệt kê trong commit (phần agent/gates/server làm ở Task 3).
- [ ] **Step 4: Chạy lại + `tests/test_temporal_hybrid.py`, `tests/test_temporal_qa.py` (sửa fixture sang `HashEmbedder`)** → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): chỉ mục luật chỉ dense qua khóa nội dung, gỡ BM25 khỏi VersionedIndex`.

---

### Task 3: Các điểm gọi còn lại trên đường luật (cổng truy xuất, agent, server) + test chứng minh không còn BM25

**Files:**
- Modify: `src/rag/watch/gates.py` (`run_probes`, `cached_base_probes`), `src/rag/agent/temporal.py:76-95,212-224`, `ui/server.py` (`make_legal_runtime_factory`, nhãn `retrieval` dòng ~646, `_shared_legal_dense`), `ui/legal_api.py` (`runtime()`, bỏ `_dense_enabled/_accepts_dense/upgrade`), `ui/legal_runtime.py` (bỏ job `upgrade`)
- Test: `tests/test_law_path_no_bm25.py`, `tests/test_legal_runtime.py`, `tests/test_watch_gates.py` (tên thật: `ls tests | grep -i gate`)

**Interfaces:**
- Consumes: `VersionedIndex`, `wiring.open_legal_dense` (Task 2).
- Produces:
  - `run_probes(index: VersionedIndex, probes, k) -> dict[str, dict]` (nhận chỉ mục đã dựng thay vì tự `VersionedIndex(store)`); `cached_base_probes(ctx, snapshot_id)` dựng chỉ mục qua `ctx.prepare_index(snapshot_id)` (Task 7); tên file cache thêm `-dense` để không đọc nhầm kết quả BM25 cũ: `{snapshot_id}-{gates.version}-dense.json`. Không có `ctx.prepare_index` ⇒ cổng truy xuất báo `GateFinding(ok=False, reason="Không có chỉ mục vector để chạy cổng truy xuất")` (giữ mục, KHÔNG tự đạt).
  - `make_runtime(snapshot_id) -> LegalRuntime` (một tham số): luôn dense; embed/Qdrant lỗi ⇒ ném (KHÔNG fallback BM25). `LEGAL_DENSE=0` bị bỏ: nếu đặt, log cảnh báo và bỏ qua.
  - `JobKind = Literal["upload", "review", "reindex"]`; `WriteWorker.upgrade` bị xóa; `RuntimeHolder.offer` bỏ ngoại lệ "nâng cấp cùng snapshot BM25→Dense" (cùng snapshot ⇒ `False`).
  - `ui/server.py` nhãn `"retrieval": "dense"`.

- [ ] **Step 1: Test đỏ — `tests/test_law_path_no_bm25.py`.** Fixture: `monkeypatch` thay `rag.index.bm25_index.BM25Index.build` và `.search` bằng hàm ném `AssertionError("BM25 được gọi trên đường luật")`, cùng với `rag.temporal.index`/`rag.agent.temporal` nếu chúng đã `import BM25Index`. Các test (dùng kho luật mẫu của `tests/test_temporal_qa.py` + `HashEmbedder`): `test_versioned_index_build_and_search`, `test_temporal_qa_ask_with_legacy_search_none` (`TemporalQA.ask(...)` đi hết dòng thời gian → truy xuất → trả lời, LLM giả), `test_probe_gate_uses_dense` (chạy `run_probes`), `test_temporal_agent_retriever_has_no_bm25_arm` (dựng `TemporalRetriever` agent trên chỉ mục luật; `retrieval_mode == "dense"`), `test_runtime_factory_has_no_bm25_fallback` (embedder ném lỗi ⇒ `make_runtime` ném, không trả runtime). Thêm test cô lập: `BM25Index` của đường tài liệu thường vẫn dùng được (đảm bảo không gỡ nhầm) — `test_document_pipeline_bm25_untouched` dựng `BM25Index().build([...])` ngoài monkeypatch.
- [ ] **Step 2: Chạy → đỏ** (`run_probes` còn BM25, agent còn bm25).
- [ ] **Step 3: Sửa từng điểm gọi theo Interfaces.** Ở `agent/temporal.py`: arm bm25 = `_EmptyArm` đã lọc theo `allowed`, `self.retrieval_mode = "dense"`, giữ nguyên `bm25_rrf_weight` truyền (vô hại). Ở `server.py`: xóa nhánh `build(None)` + `dense=False`; `RuntimeHolder` khởi tạo bằng `make_runtime`. Đọc lại `legal_api.py` `maybe_retry_index/follow_release` để không gọi `upgrade`.
- [ ] **Step 4: Chạy** `tests/test_law_path_no_bm25.py tests/test_legal_runtime.py tests/test_watch_gates.py tests/test_temporal_agent*.py -q` (tìm tên bằng `ls tests | grep -i temporal`) → xanh; sửa test cũ phụ thuộc "BM25 trước, Dense sau".
- [ ] **Step 5: Commit** — `feat(team-4.2): bỏ BM25 khỏi đường hỏi đáp luật (chỉ mục, cổng truy xuất, agent, server)`.

---

### Task 4: `build_id` tính cả nội dung thao tác (SAU Task 1–2)

**Files:**
- Modify: `src/rag/legal/service.py` (`_inputs` ~dòng 152; `code_version` mặc định `"legal-v3"` → `"legal-v4"`)
- Test: `tests/test_build_id_content.py`

**Interfaces:**
- Produces: `LegalService._inputs(doc, ops) -> str` băm thêm, theo từng thao tác: `new_text`, `old_phrase`, `old_text`, `target`, `anchor`, `operation_type` (cùng `operation_id:review_status:effective_from` cũ). Ghi chú thứ tự: đổi một lần toàn bộ `build_id` — chỉ an toàn vì vector đã khóa theo nội dung (Task 1) nên không tốn embedding.

- [ ] **Step 1: Test đỏ** — `test_build_id_changes_when_new_text_changes` (hai kho giống hệt, cùng `operation_id`/trạng thái/ngày, chỉ khác `new_text` ⇒ `build_law` ra `build_id` khác); `test_build_id_stable_for_identical_inputs`; `test_amended_text_same_status_gets_new_vector` (tái hiện lỗi "vector cũ dưới chunk id cũ": sửa nội dung thao tác, build lại, `VersionedIndex.build()` ⇒ chunk của Điều đã đổi embed mới, tìm bằng cụm từ mới thấy Điều đó); `test_unchanged_docs_reuse_vectors_after_codeversion_bump` (build_id đổi nhưng `embed` đếm 0 cho tài liệu không đổi nội dung).
- [ ] **Step 2: Chạy → đỏ.**
- [ ] **Step 3: Cài `_inputs` + bump `code_version`.** Kiểm `grep -rn "legal-v3" src tests ui docs` và cập nhật mọi nơi so sánh cứng.
- [ ] **Step 4: Chạy** `tests/test_build_id_content.py tests/test_legal_service.py tests/test_snapshots_stage.py -q` (tên file service: `ls tests | grep -i legal_service`) → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): build_id tính cả nội dung thao tác sửa đổi`.

---

### Task 5: Ngày hiệu lực không rõ không rơi về 1900-01-01

**Files:**
- Modify: `src/rag/legal/chunks.py` (`VersionedChunk.start_known`), `src/rag/temporal/index.py` (`_allowed`), `src/rag/legal/builder.py` (chỉ thêm hằng/đánh dấu nếu thiếu; KHÔNG đổi lược đồ cột `valid_from`)
- Test: `tests/test_unknown_effective_date.py`

**Interfaces:**
- Produces: `VersionedChunk.start_known: bool` — `False` khi `valid_from == FALLBACK_START` và `status_reasons` chứa mục bắt đầu bằng `"effectivity.unresolved"` (đúng cờ mà `builder.py:227` đã gắn). `VersionedIndex(..., today: Callable[[], date] = date.today)`. `_allowed`: chunk `start_known=False` chỉ khớp khi khoảng hỏi `[start, end]` có `end >= today()` (hỏi hiện tại); ngày quá khứ không bao giờ khớp. Chunk đó vẫn mang `needs_review` sẵn có (không đổi).

- [ ] **Step 1: Test đỏ** — kho mẫu có Điều với `vbpl_effective_from=None` và cờ `effectivity.unresolved`: `test_unknown_start_not_returned_for_past_day` (hỏi `date(2010,1,1)` ⇒ không có chunk đó); `test_unknown_start_returned_for_today_with_needs_review`; `test_known_start_unchanged` (phiên bản bình thường không đổi hành vi); `test_1900_never_in_answer_dates` (không còn chuỗi `1900-01-01` trong `ContextItem` hiển thị — dùng `TemporalQA.ask` với LLM giả).
- [ ] **Step 2: Chạy → đỏ.**
- [ ] **Step 3: Cài `start_known` + `_allowed`.** Đọc `src/rag/temporal/timeline.py`, `answer.py`, `rules.py` tìm chỗ in/so `valid_from`: nếu `start_known` False thì hiển thị "không rõ" thay vì 1900 (chỉ sửa chỗ in ra; không đổi dữ liệu).
- [ ] **Step 4: Chạy** `tests/test_unknown_effective_date.py tests/test_temporal_index.py tests/test_temporal_answer.py tests/test_temporal_timeline.py -q` → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): ngày hiệu lực không rõ không khớp ngày lịch sử`.

---

### Task 6: Manifest chỉ mục theo snapshot

**Files:**
- Create: `src/rag/index/manifest.py`
- Test: `tests/test_index_manifest.py`

**Interfaces:**
- Consumes: `VersionedIndex.chunks/rows/_state.by_key`, `content_key`, `VectorIndex.keys_present`.
- Produces:
  - `build_manifest(index: VersionedIndex, snapshot_id: str, *, parent: dict | None, chunker: dict) -> dict` với khóa: `schema=1`, `snapshot_id`, `parent_snapshot_id`, `embed_model`, `dim`, `chunker` (`{"max_syllables": 300, "version": <hằng trong chunks.py>}`), `counts` (`chunks`, `keys`, `active`), `chunks`: danh sách `{chunk_id, key, text_sha, article_id, document_key, valid_from, valid_to, start_known, status}` (KHÔNG chứa văn bản — văn bản đã ở catalog của snapshot), `diff` (so với `parent`: `added`, `changed` (cùng `article_id`+`valid_from`, khác `text_sha`), `left_active` (đang hoạt động `valid_to is None` ở cha, không còn ở con) — theo `key`/`article_id`; `parent` None ⇒ `{"parent_manifest_missing": true}`).
  - `write_manifest(dir: Path, manifest: dict) -> Path` ghi nguyên tử `dir/<snapshot_id>.json` (thư mục `legal/manifests/`, tồn tại sau khi thư mục snapshot bị nén/dọn), `read_manifest(dir, snapshot_id) -> dict | None`.
  - `verify_manifest(manifest: dict, index: VersionedIndex) -> list[str]` — lỗi tiếng Việt: số chunk khác `counts.chunks`; thiếu khóa nào trong `dense.keys_present` (phải phủ 100%); `embed_model/dim` khác embedder. KHÔNG kiểm BM25.

- [ ] **Step 1: Test đỏ** — `test_manifest_counts_and_diff_vs_parent` (cha có Điều A, B; con sửa B, thêm C, B cũ hết hoạt động ⇒ `diff.added=[C]`, `changed=[B]`); `test_verify_ok_when_dense_covers_all`; `test_verify_reports_missing_keys` (xóa một điểm khỏi store ⇒ lỗi nêu số khóa thiếu); `test_verify_reports_model_mismatch`; `test_manifest_written_atomically_and_readable_after_snapshot_dir_removed`; `test_parent_missing_flag`.
- [ ] **Step 2: Chạy → đỏ.**
- [ ] **Step 3: Cài `manifest.py`** theo Interfaces (JSON `sort_keys`, `ensure_ascii=False`).
- [ ] **Step 4: Chạy** `tests/test_index_manifest.py -q` → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): manifest chỉ mục theo snapshot và kiểm dense phủ 100%`.

---

### Task 7: Chuẩn bị rồi mới chuyển — một đường duy nhất cho W05, upload, review

**Files:**
- Modify: `src/rag/watch/__init__.py` (`W05Context.prepare_index`, `open_context(..., prepare_index=None)`), `src/rag/watch/gateway.py` (`_attempts`/`_run_gates`), `src/rag/watch/gates.py`, `ui/legal_api.py` (đặt `ctx.prepare_index`), `ui/legal_runtime.py` (`WriteWorker._index` dùng runtime đã chuẩn bị, `LegalRuntime.bind_release`), `ui/server.py` (`make_runtime` tách `prepare`), `src/rag/legal/__main__.py` + `src/rag/watch/__main__.py` (CLI tạo `prepare_index` mặc định từ `Settings`)
- Test: `tests/test_prepare_then_switch.py`, bổ sung `tests/test_watch_gateway.py`, `tests/test_entrypoints_gateway.py`

**Interfaces:**
- Consumes: `VersionedIndex` (Task 2), `build_manifest/write_manifest/verify_manifest` (Task 6), `ReleaseManager.publish_release` (đã có).
- Produces:
  - `W05Context.prepare_index: Callable[[str], VersionedIndex] | None = None`. Hợp đồng: dựng `VersionedIndex` (dense) cho snapshot `staged`, embed phần thiếu, TRẢ chỉ mục đã build; ném khi dense lỗi. Triển khai thật ở `legal_api` bọc `make_runtime`-phần-chỉ-mục và giữ runtime đã chuẩn bị trong `WriteWorker._prepared: dict[snapshot_id, LegalRuntime]`.
  - `apply_change`: sau dựng + phân tích (`_analyze`), TRƯỚC `_run_gates`: `index = ctx.prepare_index(staged_id)`; lỗi ⇒ `_hold(..., action="index_not_ready", reason="Chưa dựng được chỉ mục vector cho bản nháp: <lỗi>")`, `status="held"`, CURRENT/RELEASE không đổi, bản nháp bị bỏ như các lần giữ khác. Có chỉ mục: `verify_manifest(build_manifest(...), index)` rỗng, nếu không ⇒ giữ với `action="manifest_mismatch"`. Cổng truy xuất dùng `run_probes(index, ...)` trên chỉ mục này. Sau công bố: `write_manifest(...)` (nếu lỗi ghi chỉ log, không hoàn tác phát hành).
  - `WriteWorker._index(job)`: lấy `_prepared.pop(sid)` nếu có (`rt.bind_release(release_id)` đặt `rt.release_id`, `rt.qa.release_id`) rồi `holder.offer`; không có (khởi động, rollback, `reindex`) ⇒ `make_runtime(sid)` như cũ.
  - Mọi nguồn thay đổi (`upload`, `review`, W05 `law_item`, CLI) đã đi qua `apply_change` (Đợt 2); test khẳng định cả ba đều gọi `prepare_index` đúng một lần trước `publish_release`.
  - CLI: `open_context(..., prepare_index=wiring.cli_prepare_index(settings))`; không dựng được embedder (thiếu khóa) ⇒ `prepare_index=None` ⇒ mục luật bị giữ với lý do "Không có chỉ mục vector…" (an toàn; KHÔNG im lặng qua).

- [ ] **Step 1: Test đỏ** — `test_prepare_called_before_publish_for_each_source` (parametrize `upload`, `review`, `law_item`; hook ghi thứ tự: `prepare` < `publish_release`); `test_prepare_failure_holds_and_keeps_pointers` (hook ném ⇒ item `held`, `CURRENT` và `RELEASE` không đổi, không còn snapshot `validated` mồ côi); `test_manifest_mismatch_holds` (store thiếu điểm); `test_gate_probes_use_prepared_index`; `test_worker_reuses_prepared_runtime` (số lần `make_runtime` cho snapshot đó = 1; holder chuyển sang runtime mới có `release_id`); `test_no_prepare_hook_holds_law_change` (ctx không hook ⇒ giữ, lý do tiếng Việt); `test_crash_between_prepare_and_publish_leaves_orphans_harmless` (mô phỏng: hook chạy xong, rồi `publish_release` ném ⇒ lần áp dụng lại: `embed` đếm 0).
- [ ] **Step 2: Chạy → đỏ** — `.venv/Scripts/python.exe -m pytest tests/test_prepare_then_switch.py -q`.
- [ ] **Step 3: Cài hook trong `gateway._attempts`** (thứ tự: stage → `_analyze` → `prepare_index` → manifest → `_run_gates` → `publish_release`), thêm `ctx.prepare_index` ở `W05Context`/`open_context`, `WriteWorker._prepared`, `LegalRuntime.bind_release`, CLI mặc định. Cập nhật fixture test gateway hiện có bằng helper `tests/helpers_prepare.py: hash_prepare_index(tmp_path) -> Callable[[str], VersionedIndex]` (HashEmbedder, `InMemoryVectorStore`).
- [ ] **Step 4: Chạy** `tests/test_prepare_then_switch.py tests/test_watch_gateway.py tests/test_gateway_e2e.py tests/test_gateway_guard.py tests/test_entrypoints_gateway.py tests/test_legal_runtime.py -q` → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): chuẩn bị chỉ mục vector và kiểm manifest trước khi công bố`.

---

### Task 8: `degraded` + tự thử lại; nối holder theo RELEASE nếu còn thiếu

**Files:**
- Modify: `ui/legal_runtime.py` (`RuntimeHolder.status()`, `WriteWorker` thử lại), `ui/legal_api.py` (`maybe_retry_index`, `follow_release`, `/api/info`/trạng thái index), `ui/server.py` (nếu chỗ hiển thị trạng thái chat)
- Test: `tests/test_runtime_degraded.py`, `tests/test_legal_runtime.py`

**Interfaces:**
- Produces:
  - `RuntimeHolder.status() -> dict`: `{"state": "ok"|"degraded"|"unavailable", "serving_snapshot": str|None, "wanted_snapshot": str, "error": str|None, "since": iso|None, "attempts": int, "next_retry_at": iso|None}`. `degraded` khi có runtime cũ nhưng `wanted_snapshot` (theo RELEASE) khác snapshot của runtime; `unavailable` khi chưa có runtime. `ok` khi khớp.
  - `RuntimeHolder.mark_failure(snapshot_id: str, error: str)`, `mark_ok()`; `WriteWorker._index` lỗi ⇒ `mark_failure` (giữ `index_failed` như cũ) và tự xếp `reindex(force=True)` sau backoff `RETRY_S * 2**min(attempts, 5)` (tối đa 1 việc chờ cùng lúc; thành công ⇒ `mark_ok`). Không bao giờ dựng runtime không dense.
  - `legal_api` trả `index_status` = `holder.status()` ở nơi đang trả trạng thái index.
  - Đã có từ `219aa15` (chat theo RELEASE, `follow_release`, RELEASE thử lại khi `PermissionError`): KHÔNG làm lại; chỉ thêm test nếu thiếu.

- [ ] **Step 1: Đọc** `follow_release`/`maybe_retry_index` và test hiện có (`grep -n "follow_release" tests/*.py`); ghi vào commit những gì đã có, bỏ qua phần trùng.
- [ ] **Step 2: Test đỏ** — `test_embed_failure_keeps_old_runtime_and_marks_degraded` (RELEASE chuyển sang snapshot mới, `make_runtime` ném ⇒ `holder.get().snapshot_id` vẫn cũ, `status()["state"]=="degraded"`, `error` có nội dung); `test_auto_retry_recovers` (lần 2 `make_runtime` thành công ⇒ `ok`, runtime mới được `offer`); `test_never_falls_back_to_bm25` (poison BM25 như Task 3 + lỗi embed ⇒ không runtime mới); `test_backoff_grows_and_single_pending_retry`; `test_holder_follows_release_written_by_other_process` (chỉ thêm nếu chưa có test tương đương).
- [ ] **Step 3: Chạy → đỏ.**
- [ ] **Step 4: Cài trạng thái + thử lại** (đồng hồ tiêm được `now`/`sleep` để test không chờ thật).
- [ ] **Step 5: Chạy** `tests/test_runtime_degraded.py tests/test_legal_runtime.py tests/test_legal_api*.py -q` (tìm: `ls tests | grep -i legal_api`) → xanh; **Commit** — `feat(team-4.2): holder báo degraded và tự thử lại, không hạ xuống chế độ kém hơn`.

---

### Task 9: Đồ thị chỉ ghi phần bị ảnh hưởng

**Files:**
- Modify: `src/rag/legal/graph/build.py` (`fingerprints`), `src/rag/legal/graph/neo4j_store.py` (`publish_delta`), `src/rag/legal/graph/service.py` (`sync_legal_graph`)
- Create: `src/rag/legal/graph/fingerprint.py`
- Test: `tests/test_legal_graph_delta.py` (không cần Neo4j: store giả), bổ sung `tests/test_legal_graph_neo4j.py` (bỏ qua khi không có Neo4j, như các test cùng file)

**Interfaces:**
- Consumes: `LegalGraphBuild`, `LegalGraphStore.publish`.
- Produces:
  - `graph_fingerprints(build: LegalGraphBuild) -> dict` = `{"nodes": {node_id: sha}, "edges": {edge_key: sha}}` (sha của `label` + `props` TRỪ `build_id`; edge_key = `typ|src|dst|sha(props)`), `save_fingerprints(dir, build_id, fp)` / `load_fingerprints(dir, build_id) -> dict | None` (thư mục `legal/graph_fp/`).
  - `graph_delta(base_fp: dict, new_fp: dict) -> GraphDelta(dropped_nodes: set[str], new_nodes: set[str], dropped_edges: set[str], new_edges: set[str])`.
  - `LegalGraphStore.publish_delta(build, base_build_id, delta, *, batch=2000, before_switch=None)`: (a) tạo nút mới/đổi từ Python; (b) sao chép phía máy chủ (Cypher theo từng nhãn trong `_LABELS`) các nút `build_id=base` KHÔNG thuộc `dropped_nodes`, đặt `build_id=<mới>`; (c) tạo cạnh mới/đổi từ Python; (d) sao chép cạnh cũ không thuộc `dropped_edges`, nối bằng `node_id` ở build mới; (e) kiểm `count` nút/cạnh của build mới == `len(build.nodes/edges)`, lệch ⇒ xóa build dở và ném `GraphUnavailable` (con trỏ không đổi); (f) đổi con trỏ như `publish`. Build cũ KHÔNG bị xóa (người đọc ghim còn dùng).
  - `sync_legal_graph(manager, store, *, release=None, base_snapshot_id: str | None = None, fp_dir: Path | None = None)`: có fingerprint của build cha (`graph_build_id(base_snapshot_id)`) và `GRAPH_VERSION` không đổi ⇒ `publish_delta`; thiếu ⇒ `publish` đầy đủ (rồi lưu fingerprint). Trả thêm `{"mode": "delta"|"full", "nodes_written", "nodes_cloned"}`. `base_snapshot_id` lấy từ `old.legal_snapshot_id` ở `after_release` (rollback cũng dùng được).
- Ruling: dựng đầy đủ bằng Python mỗi lần (rẻ hơn ghi Neo4j, đúng theo cấu trúc, tự bắt cả cạnh liên văn bản như `REFERS_TO` đổi do văn bản khác); chỉ phần GHI là delta. Bước đo ở Step 1.

- [ ] **Step 1: Đo (không ghi gì)** — script một lần trong scratchpad: `build_legal_graph(store, current_snapshot)` trên snapshot đang phục vụ, in thời gian dựng, số nút/cạnh, và số nút/cạnh khác nhau giữa hai snapshot liên tiếp (qua `graph_fingerprints`). Ghi kết quả vào mô tả commit; nếu thời gian dựng Python > thời gian ghi Neo4j ước tính (nút/2000 batch), vẫn giữ thiết kế nhưng ghi nhận ở file hạn chế.
- [ ] **Step 2: Test đỏ** — `test_fingerprint_ignores_build_id`; `test_delta_only_changed_article_touches_few_nodes` (hai build giả: đổi một Điều ⇒ `new_nodes`/`dropped_nodes` chỉ gồm `ProvisionVersion` của Điều đó + nút bị đổi theo, và `len(delta) << len(build.nodes)`); `test_delta_covers_cross_document_edge_change` (văn bản B đổi làm cạnh `REFERS_TO` từ A đổi ⇒ cạnh đó nằm trong `new_edges`); `test_delta_publish_equals_full_publish` (store giả in-memory: kết quả sau `publish_delta` có đúng tập nút/cạnh của `publish` đầy đủ); `test_delta_count_mismatch_keeps_pointer` ; `test_missing_fingerprint_falls_back_to_full`.
- [ ] **Step 3: Chạy → đỏ.**
- [ ] **Step 4: Cài** `fingerprint.py`, `publish_delta`, nhánh trong `sync_legal_graph`, và `after_release` (`ui/w05_api.py:40-45`, `watch/__main__.py:46-50`, `legal/__main__.py:55-64`) truyền `base_snapshot_id`.
- [ ] **Step 5: Chạy** `tests/test_legal_graph_delta.py tests/test_legal_graph.py tests/test_legal_graph_hardening.py -q` → xanh; **Commit** — `feat(team-4.2): đồ thị luật chỉ ghi phần bị ảnh hưởng (dấu vân tay + sao chép phía máy chủ)`.

---

### Task 10: Nén snapshot bị release cũ ghim, vẫn đọc lại được

**Files:**
- Modify: `src/rag/legal/snapshots.py` (`cleanup`), `src/rag/watch/releases.py` (chỉ nếu `rollback`/tại-ngày-D gọi `store()` theo cách chặn việc giải nén)
- Test: `tests/test_snapshot_archive_pinned.py`, bổ sung `tests/test_legal_snapshots.py`

**Interfaces:**
- Produces: `SnapshotManager.cleanup(keep=3, in_use=())` — `protected = {current, *in_use}` (BỎ `*self.pinned()`); snapshot đang được ghim nhưng không `protected` và nằm ngoài `keep` mới nhất ⇒ NÉN (`_archive`, kiểm sha256 như hiện tại) rồi dọn thư mục; KHÔNG xóa dòng index, KHÔNG bỏ ghim (pin vẫn nghĩa "không bao giờ xóa dữ liệu"). Thêm `protected` snapshot của release hiện hành (`in_use` ở `WriteWorker._after` đã chứa runtime đang phục vụ; thêm `ReleaseManager.current().legal_snapshot_id` vào `in_use` ở `ui/legal_runtime.py::_after`). `SnapshotManager.disk_usage() -> dict` (`{"unpacked_bytes", "archived_bytes", "n_unpacked", "n_archived"}`) cho trang Admin/tài liệu.
- Không đổi: `store(snapshot_id)` giải nén theo nhu cầu (`_unarchive`); `failed` > 7 ngày vẫn xóa thật.

- [ ] **Step 1: Test đỏ** — `test_pinned_old_snapshot_is_archived_not_kept_raw` (tạo 6 snapshot published, ghim bởi `release:r1`, `cleanup(keep=1)` ⇒ thư mục gốc của snapshot cũ bị dọn, `archive/<id>.sqlite.gz` + `.sha256` tồn tại, vẫn `pinned()`); `test_archived_pinned_snapshot_still_readable_for_day_query` (`store(id).versions(...)` đọc đúng sau khi nén — so với bản trước nén); `test_rollback_to_archived_release_works` (`ReleaseManager.rollback` về release cũ đã nén ⇒ snapshot được giải nén, `CURRENT` và `RELEASE` khớp); `test_current_and_in_use_never_archived`; `test_corrupt_archive_keeps_original_folder` (làm hỏng `.sha256` ⇒ thư mục gốc còn nguyên, trả về không trong `removed`); `test_disk_usage_reports_counts`.
- [ ] **Step 2: Chạy → đỏ** — `.venv/Scripts/python.exe -m pytest tests/test_snapshot_archive_pinned.py -q`.
- [ ] **Step 3: Sửa `cleanup`, thêm `disk_usage`, bổ sung `in_use` ở `WriteWorker._after`.** Kiểm chéo nơi đọc snapshot cũ: `grep -n "snapshots.store(\|snapshots.service(" src ui | head -40` và xác nhận không có đường nào dùng `catalog_path` trực tiếp (bỏ qua giải nén).
- [ ] **Step 4: Chạy** `tests/test_snapshot_archive_pinned.py tests/test_legal_snapshots.py tests/test_snapshots_stage.py tests/test_watch_releases.py -q` → xanh.
- [ ] **Step 5: Commit** — `feat(team-4.2): nén snapshot bị release cũ ghim, vẫn đọc lại và rollback được`.

---

### Task 11: Điền `vector-v2` từ cache, đo chi phí bằng HashEmbedder, tài liệu

**Files:**
- Create: `src/rag/index/vector_v2.py`
- Modify: `docs/W05_VAN_HANH.md` (mục "Chỉ mục luật": dense-only, `vector-v2`, `degraded`, nén snapshot), file hạn chế đã có của W04/W05 (`grep -rl "hạn chế" docs | head` để tìm file gom lỗi/hạn chế)
- Test: `tests/test_vector_v2_migration.py`

**Interfaces:**
- Consumes: `open_legal_dense`, `VersionedIndex`, `content_key`.
- Produces:
  - `python -m rag.index.vector_v2 migrate [--snapshot ID] [--dry-run]`: mặc định snapshot của release hiện hành; `--dry-run` chỉ đếm khóa thiếu (qua `EmbeddingCache.get_many` + `VectorIndex.keys_present`), KHÔNG gọi embedder; không dry-run ⇒ `VersionedIndex.build()` (cache embedding trả vector, chỉ phần không có trong cache mới gọi API) rồi `verify_manifest`. In: số chunk, số khóa duy nhất, số khóa đã có, số cần embed. KHÔNG xóa `legal/vector` cũ.
  - `estimate_cost(old_index: VersionedIndex, new_index: VersionedIndex) -> dict` (`{"chunks_new", "keys_new", "keys_reused", "reuse_ratio"}`) dùng cho báo cáo/test.

- [ ] **Step 1: Test đỏ** (chỉ `HashEmbedder` có bộ đếm gọi, store trong bộ nhớ) — `test_migrate_dry_run_never_calls_embedder`; `test_migrate_counts_unique_keys_less_than_chunks` (chunk trùng nội dung nhiều phiên bản ⇒ `keys < chunks`); `test_change_one_article_embeds_only_new_chunks` (build snapshot A, áp một thay đổi sửa 1 Điều của 1 tài liệu trong N tài liệu qua `build_all` rồi build snapshot B ⇒ số text embed lần hai == số chunk mới/đổi của Điều đó, `reuse_ratio > 0.95`; Review Focus 2); `test_old_vector_dir_untouched`.
- [ ] **Step 2: Chạy → đỏ.**
- [ ] **Step 3: Cài CLI + `estimate_cost`**; `main()` không đọc `.env`/khóa nếu `--dry-run` chỉ dùng cache cục bộ.
- [ ] **Step 4: Cập nhật tài liệu** (đường hỏi đáp luật không còn BM25; thư mục `vector-v2`; cách chạy `migrate --dry-run`; trạng thái `degraded`; chính sách nén; `legacy_search` vẫn dùng pipeline chính) và thêm hạn chế còn lại vào file hạn chế (xem Self-review).
- [ ] **Step 5: Chạy** `tests/test_vector_v2_migration.py -q` → xanh; chạy gộp theo nhóm đã sửa: `tests/test_vector_content_key.py tests/test_temporal_index.py tests/test_law_path_no_bm25.py tests/test_build_id_content.py tests/test_unknown_effective_date.py tests/test_index_manifest.py tests/test_prepare_then_switch.py tests/test_runtime_degraded.py tests/test_legal_graph_delta.py tests/test_snapshot_archive_pinned.py tests/test_vector_v2_migration.py -q`.
- [ ] **Step 6: Commit** — `feat(team-4.2): điền vector-v2 từ cache, ước lượng chi phí, tài liệu Đợt 3`.

---

## Self-review (đã chạy)

- Phủ spec Đợt 3: vector khóa nội dung (T1, T11), build_id nội dung SAU khóa (T4), manifest (T6), chuẩn bị-rồi-chuyển (T7), degraded + thử lại (T8), holder theo RELEASE (đã có; chỉ test bổ sung, T8), ngày không rõ (T5), kho lịch sử nén (T10), đo chi phí bằng HashEmbedder (T11). Điều chỉnh người dùng: không dựng BM25, BM25 gỡ khỏi đường luật + test chứng minh (T2, T3), manifest không kiểm BM25 (T6), graph delta (T9), nén snapshot ghim (T10).
- Lệch có chủ đích so với spec/người dùng (xem Ruling trong báo cáo giao việc): manifest không chứa văn bản; manifest lưu ở `legal/manifests/`; chuẩn bị chỉ mục chạy TRƯỚC cổng truy xuất (vì cổng nay cần dense của bản nháp); chưa có hook ⇒ giữ mục thay vì tự đạt; mục bị giữ vì chỉ mục chưa dựng được không tự áp dụng lại (Admin áp dụng tay); `LEGAL_DENSE=0` bị bỏ.
- Hạn chế còn lại cần ghi file hạn chế: đồ thị vẫn dựng đầy đủ bằng Python; dense search chấm toàn bộ điểm của store rồi lọc (chưa lọc theo tập khóa trong Qdrant); `vector` cũ chưa tự xóa; `legacy_search` còn BM25 (đường tài liệu thường).
