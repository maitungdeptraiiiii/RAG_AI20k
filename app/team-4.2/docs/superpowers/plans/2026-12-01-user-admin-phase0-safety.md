# Đợt 0 — An toàn trước (User/Admin refactor) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ngừng xóa phiên bản kho luật cũ (nén thay vì xóa), vá hai lỗ hổng đọc file và các điểm cứng hóa server, trước khi làm đăng nhập (Đợt 1).

**Architecture:** Sửa tại chỗ 5 điểm độc lập: `SnapshotManager.cleanup` (nén vào `legal/archive/`, `store()` tự giải nén khi cần), `discovery` (không xóa file `raw/`), `_find_doc_file` (danh sách trắng `raw/`), `/api/ingest` (chỉ http(s), chặn địa chỉ nội bộ, không ghi đè file), `Starlette(debug=False)` + CORS hẹp. Không đổi lược đồ dữ liệu.

**Tech Stack:** Python 3.12, pytest, Starlette, `gzip`/`hashlib` stdlib. Chạy từ `app/team-4.2` (`.venv/Scripts/python.exe -m pytest`).

**Spec:** `docs/superpowers/specs/2026-12-01-user-admin-law-update-design.md` §4 Đợt 0 (§1 lý do).

## Global Constraints

- Không xóa bản kho luật đã phát hành; chỉ staging `failed` quá 7 ngày được xóa (`_FAILED_RETENTION`).
- Không dựng embedding thật, không khởi động server 8501, không đụng `data/team-4.2/*` thật: test chỉ dùng `tmp_path`.
- Không chạy cả bộ test (RAM/đĩa): chạy các file được nêu trong từng bước.
- Thông báo lỗi và chú thích bằng tiếng Việt như phần còn lại của dự án. Không thêm regex/heuristic mới.
- Commit message kết thúc bằng dòng `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Không push.

## Review Focus

- Snapshot đã nén rồi được yêu cầu lại (`store(id)`) nhiều lần: giải nén một lần, không hỏng file; chạy `cleanup` hai lần không lỗi.
- Giải nén lỗi / archive hỏng checksum: `cleanup` KHÔNG xóa thư mục gốc (chỉ xóa sau khi kiểm xong); báo lỗi rõ khi `store()`.
- `cleanup` không động tới snapshot đang công bố, được ghim, hoặc `in_use` (hành vi cũ giữ nguyên).
- `/doc/<tên>` không bao giờ trả file nằm ngoài `raw/` dù trùng tên (vd. `original.pdf` của hợp đồng, file trong `legal/`).
- URL `file:///`, `C:\...`, `/etc/passwd`, `http://127.0.0.1/`, `http://169.254.169.254/`, `http://localhost:8501/` đều bị từ chối trước khi tải.
- Hai file upload cùng tên khác nội dung không ghi đè nhau; cùng tên cùng nội dung dùng lại file cũ.

## File Structure

- Modify `src/rag/legal/snapshots.py` — `cleanup` nén thay vì xóa; `store()` giải nén; `archive_dir`.
- Modify `src/rag/legal/discovery.py` — bỏ 2 chỗ `unlink`.
- Create `src/rag/ingest/netguard.py` — `assert_public_http_url`.
- Modify `ui/server.py` — `_find_doc_file`, nhánh `url` và tên file trong `/api/ingest`, `debug`, CORS.
- Tests: `tests/test_legal_snapshots.py` (sửa 2 test, thêm test), `tests/test_legal_discovery.py` (thêm), `tests/test_netguard.py` (mới), `tests/test_server_docs.py` (thêm), `tests/test_server_hardening.py` (mới).
- Docs: `docs/W05_VAN_HANH.md` (mục lưu trữ lịch sử).

---

### Task 1: Snapshot không bị xóa — nén vào `legal/archive/`

**Files:**
- Modify: `src/rag/legal/snapshots.py` (`cleanup` ~dòng 536-561, `store` ~dòng 252-264, `__init__` ~dòng 154)
- Test: `tests/test_legal_snapshots.py`

**Interfaces:**
- Produces: `SnapshotManager.archive_dir: Path` (= `legal_dir / "archive"`); `SnapshotManager.cleanup(keep=3, in_use=()) -> list[str]` trả id các snapshot **vừa được nén** (và staging `failed` quá hạn đã xóa); `store(snapshot_id)` giải nén tự động khi thư mục không còn catalog mà có `archive/<id>.sqlite.gz`.
- Consumes: `_FAILED_RETENTION`, `self.pinned()`, `self.current()`.

- [ ] **Step 1: Sửa và thêm test (đỏ)**
  - Sửa `test_cleanup_keeps_three_current_and_in_use`: giữ các khẳng định về id trả về, nhưng thay `not (tmp_path/"snapshots"/ids[1]).exists()` bằng: thư mục `snapshots/<ids[1]>` không còn **và** `tmp_path/"archive"/f"{ids[1]}.sqlite.gz"` tồn tại.
  - Sửa `test_store_of_removed_snapshot_raises_without_recreating` thành `test_store_of_archived_snapshot_is_restored`: sau `cleanup(keep=1)`, `mgr.store(boot)` KHÔNG ném; đọc được `documents()` giống trước khi nén (so sánh `{d.document_key}` trước/sau); thư mục `snapshots/<boot>/catalog.sqlite` tồn tại lại; gọi `cleanup(keep=1)` lần hai trả `[boot]` hoặc `[]` nhưng không ném, và `store(boot)` vẫn đọc được.
  - Thêm `test_corrupt_archive_is_not_used_and_original_is_not_deleted`: nén snapshot, sửa 1 byte trong file `.gz`, `store(boot)` ném `FileNotFoundError` hoặc `OSError` có chứa "archive"; và thêm biến thể: giả lập lỗi kiểm checksum khi nén (monkeypatch `hashlib.sha256` không cần — dùng cách làm hỏng bằng cách monkeypatch hàm giải nén kiểm tra trả sai) ⇒ thư mục gốc còn nguyên, snapshot không bị đánh dấu đã nén.
  - Thêm `test_pinned_snapshot_is_never_archived` (giữ hành vi cũ cho `pin`).
  - Thêm `test_failed_staging_older_than_7_days_is_still_deleted` — đã có (`test_cleanup_removes_old_failed_staging`), giữ nguyên, chỉ xác nhận vẫn xanh.
- [ ] **Step 2: Chạy `pytest tests/test_legal_snapshots.py -q` — xác nhận các test mới/sửa FAIL vì thiếu archive.**
- [ ] **Step 3: Cài đặt.**
  - `archive_dir` tạo lười (khi cần nén).
  - Trong `cleanup`, với snapshot `published` ngoài `keep` mới nhất, không thuộc `protected`, chưa nén: nén `catalog.sqlite` bằng `gzip` ra `archive/<id>.sqlite.gz.tmp`, giải nén thử tính sha256 so với sha256 file gốc, đổi tên thành `.sqlite.gz`, **sau đó** mới `rmtree` thư mục và ghi `removed_at` (cột giữ ý nghĩa "thư mục đã dọn"). Bất kỳ lỗi nào trước khi `rmtree` ⇒ xóa file tạm, bỏ qua snapshot đó, ghi `log.warning`, không đánh dấu.
  - Nếu `archive/<id>.sqlite.gz` đã có (lần nén trước, hoặc đã giải nén lại) ⇒ chỉ `rmtree` và đánh dấu, không nén lại.
  - Staging `failed` quá hạn: giữ hành vi cũ (xóa thật, không nén).
  - `store(snapshot_id)`: bỏ nhánh ném khi `removed_at`; thay bằng: nếu `catalog_path` không có mà có `archive/<id>.sqlite.gz` ⇒ giải nén vào `snapshots/<id>/catalog.sqlite` (qua file tạm rồi `os.replace`), kiểm sha256 ghi cạnh archive (`<id>.sqlite.gz.sha256`, ghi lúc nén). Hỏng ⇒ ném `FileNotFoundError("… archive hỏng …")`. Không có catalog và không có archive ⇒ giữ thông báo ném hiện có.
  - `service(snapshot_id)` phải hoạt động với snapshot đã nén (kiểm bằng test: gọi `mgr.service(boot)`).
- [ ] **Step 4: Chạy lại `pytest tests/test_legal_snapshots.py tests/test_snapshots_stage.py -q` — PASS.**
- [ ] **Step 5: Commit** `fix(team-4.2): kho luật — nén snapshot cũ thay vì xóa, tự giải nén khi cần`.

---

### Task 2: Discovery không xóa file `raw/`

**Files:**
- Modify: `src/rag/legal/discovery.py` (hai lời gọi `Path(doc.raw_text_path).unlink(missing_ok=True)` ở `fetch_amender` và nhánh "không xác nhận")
- Test: `tests/test_legal_discovery.py`

**Interfaces:** Không đổi chữ ký. Hành vi mới: ứng viên không được xác nhận KHÔNG thêm vào kho nhưng file text vẫn nằm trong `raw/` (nội dung băm, dùng chung).

- [ ] **Step 1: Thêm test (đỏ)** `test_unconfirmed_candidate_does_not_delete_raw_file`: dựng kho có văn bản A đã nằm trong `raw/` (`fetch_document`), sau đó chạy `discover` với ứng viên mà `detail()` trả đúng nội dung của A (cùng checksum) nhưng không được xác nhận quan hệ; khẳng định file `A.raw_text_path` vẫn tồn tại và `LegalStore.document(A)` vẫn đọc được text. Thêm khẳng định ở `test_amendment_confirmed_by_content`: tất cả `raw_text_path` của tài liệu còn trong kho đều tồn tại.
- [ ] **Step 2: Chạy `pytest tests/test_legal_discovery.py -q -k raw_file` — FAIL.**
- [ ] **Step 3: Xóa hai lời gọi `unlink` (giữ nguyên báo cáo `rejected`).** Cập nhật docstring đầu `discover` một dòng: file text của ứng viên bị loại được giữ lại.
- [ ] **Step 4: Chạy `pytest tests/test_legal_discovery.py tests/test_watch_detect.py -q` — PASS.**
- [ ] **Step 5: Commit** `fix(team-4.2): discovery không xóa file nguồn dùng chung`.

---

### Task 3: `/doc` chỉ phục vụ file trong `raw/`

**Files:**
- Modify: `ui/server.py` `_find_doc_file` (~dòng 993-1012; xóa `_PRIVATE_DIRS` nếu không còn dùng nơi khác)
- Test: `tests/test_server_docs.py`

**Interfaces:** `_find_doc_file(settings, filename) -> Path | None` giữ chữ ký; ứng viên duy nhất: `settings.data_dir/"raw"/filename` và `Path("data/team-4.2/raw")/filename`; vẫn kiểm `is_relative_to` thư mục `raw` tương ứng và đuôi trong `_DOC_SUFFIXES`.

- [ ] **Step 1: Thêm test (đỏ)** vào `tests/test_server_docs.py`, dùng fixture `client` sẵn có:
  - Tạo `data/contracts/c-abc/original.pdf` (nội dung `b"%PDF-1.4 hop dong rieng"`) và `data/legal/uploads/u1/original.txt` (nội dung "luat rieng"); `GET /doc/original.pdf`, `/doc/original.txt`, `/api/doc_content/original.txt` ⇒ không trả nội dung đó (status 404 hoặc không chứa "hop dong rieng"/"luat rieng").
  - Tạo `data/luat-o-goc.txt` (ngoài `raw/`) ⇒ `/api/doc_content/luat-o-goc.txt` không trả nội dung.
  - Giữ nguyên các test hiện có (`test_pdf_with_vietnamese_name_is_served`, `test_normal_text_doc_still_works`, `test_traversal_*`).
- [ ] **Step 2: Chạy `pytest tests/test_server_docs.py -q` — test mới FAIL.**
- [ ] **Step 3: Cài đặt:** bỏ `rglob` và ứng viên ở gốc `data_dir`; chỉ còn hai đường `raw/`. Kiểm `resolve().is_relative_to(raw_root.resolve())`.
- [ ] **Step 4: Chạy `pytest tests/test_server_docs.py tests/test_server_ingest_flow.py -q` — PASS.**
- [ ] **Step 5: Commit** `fix(team-4.2): /doc chỉ phục vụ file nguồn trong raw/`.

---

### Task 4: `/api/ingest` — chỉ URL http(s), chặn địa chỉ nội bộ, không ghi đè file

**Files:**
- Create: `src/rag/ingest/netguard.py`
- Modify: `ui/server.py` (`ingest` handler ~dòng 878-925; `load_source` ở `src/rag/ingest/loaders.py:313` để từ chối chuỗi không phải URL **khi nguồn đến từ form `url`** — thực hiện kiểm ở handler, không đổi hành vi `load_source` cho file cục bộ hợp lệ của CLI)
- Test: `tests/test_netguard.py` (mới), `tests/test_server_ingest_flow.py` (thêm)

**Interfaces:**
- Produces: `assert_public_http_url(url: str, *, resolve: Callable[[str], list[str]] = _resolve) -> None` — ném `ValueError` (tiếng Việt) nếu scheme không phải http/https, không có host, host có tài khoản `user@`, hoặc BẤT KỲ địa chỉ IP nào host phân giải ra là private / loopback / link-local / reserved / multicast / unspecified. `_resolve(host) -> list[str]` dùng `socket.getaddrinfo`.
- Consumes: `rag.ingest.loaders.is_url`.

- [ ] **Step 1: Test (đỏ)** `tests/test_netguard.py` với `resolve` giả (không gọi mạng):
  - từ chối: `file:///etc/passwd`, `C:\\x\\y.pdf`, `/etc/passwd`, `ftp://a/b`, `http://127.0.0.1/`, `http://localhost/` (resolve → 127.0.0.1), `http://169.254.169.254/latest`, `http://[::1]/`, `http://10.0.0.5/`, `http://host-hai-dia-chi/` (resolve → ["8.8.8.8", "192.168.1.2"]), `http://user:pw@example.com/`.
  - chấp nhận: `https://vbpl.vn/x` (resolve → ["203.0.113.10"]) — dùng địa chỉ không thuộc dải private để tránh phụ thuộc cấu hình `ipaddress` (kiểm trong test rằng `203.0.113.10` được coi là công khai; nếu `ipaddress` coi dải tài liệu này là reserved thì dùng `93.184.216.34`).
  - Test tích hợp trong `tests/test_server_ingest_flow.py`: POST `/api/ingest` với form `url=/etc/hosts` và `url=http://127.0.0.1:8501/` ⇒ `results[0]` có `error` và **không** gọi `_do_ingest` (theo dõi bằng monkeypatch). Hai file upload cùng tên `a.txt` nội dung khác nhau ⇒ hai file khác nhau trong `raw/` (file thứ hai có hậu tố băm), file đầu không bị ghi đè; cùng nội dung ⇒ không tạo file mới.
- [ ] **Step 2: Chạy hai file test — FAIL.**
- [ ] **Step 3: Cài đặt** `netguard.py`; trong handler: `url` không `is_url` ⇒ `results.append({"source": u, "error": "Chỉ nhận URL http/https"})`; còn lại gọi `assert_public_http_url` trong `try`, lỗi ⇒ `error`. Tên file lưu: nếu `raw_dir/name` chưa có ⇒ dùng; có và cùng sha256 ⇒ dùng lại; có và khác ⇒ `stem_<sha8>.suffix`. Trong `load_url` thêm kiểm `assert_public_http_url` cho URL gốc trước `fetch` (chỉ khi dùng fetch mặc định của trafilatura; test truyền `fetch` giả không bị ảnh hưởng). Ghi giới hạn đã biết vào docstring `netguard`: không chặn chuyển hướng HTTP và DNS rebinding.
- [ ] **Step 4: Chạy `pytest tests/test_netguard.py tests/test_server_ingest_flow.py tests/test_server_docs.py tests/test_ingest_loaders.py -q`** (bỏ tên file không tồn tại; dùng `ls tests | grep -i loader` để chọn file loader có sẵn) — PASS.
- [ ] **Step 5: Commit** `fix(team-4.2): nạp tài liệu — chỉ URL công khai http(s), không ghi đè file cùng tên`.

---

### Task 5: Tắt `debug`, thu hẹp CORS

**Files:**
- Modify: `ui/server.py` (khối `middleware`, `Starlette(debug=True, …)` ~dòng 1473-1486)
- Test: `tests/test_server_hardening.py` (mới)

**Interfaces:** Biến môi trường `CORS_ORIGINS` (danh sách phân tách dấu phẩy); mặc định `http://127.0.0.1:5173,http://localhost:5173` (cổng dev của Vite). CORS chỉ cho phương thức GET, POST, DELETE, OPTIONS và header `Content-Type`. `debug=False`.

- [ ] **Step 1: Test (đỏ)** tải `server.py` như `tests/test_server_docs.py` (fixture riêng): (a) `server.app.debug is False`; (b) `OPTIONS /api/info` với `Origin: http://evil.example` và `Access-Control-Request-Method: POST` ⇒ không có `access-control-allow-origin: *` và không phản chiếu `evil.example`; (c) cùng request với `Origin: http://localhost:5173` ⇒ header cho phép đúng origin đó; (d) đặt `CORS_ORIGINS=http://a.test` (monkeypatch env **trước khi** nạp module) ⇒ chỉ `a.test` được phép; (e) một route ném lỗi không trả traceback trong thân phản hồi (không chứa "Traceback").
- [ ] **Step 2: Chạy — FAIL.**
- [ ] **Step 3: Cài đặt** đọc env lúc nạp module; bỏ `debug=True`.
- [ ] **Step 4: Chạy `pytest tests/test_server_hardening.py tests/test_server_docs.py tests/test_server_bind.py tests/test_w05_api.py -q` — PASS.**
- [ ] **Step 5: Commit** `fix(team-4.2): server — tắt debug, CORS chỉ nguồn dev đã khai báo`.

---

### Task 6: Tài liệu lưu trữ lịch sử và tổng kiểm

**Files:**
- Modify: `docs/W05_VAN_HANH.md` (thêm mục "Lưu trữ lịch sử kho luật")
- Modify: `docker/README.md` nếu có đoạn nhắc "dọn snapshot" (tìm bằng grep `snapshot`/`cleanup`; không có thì bỏ qua)

- [ ] **Step 1: Viết mục:** snapshot đã phát hành không bị xóa; bản ngoài 3 bản mới nhất được nén sang `legal/archive/<id>.sqlite.gz` (kèm `.sha256`), tự giải nén khi truy vấn; dung lượng ước tính (nén thường nhỏ hơn bản gốc nhiều lần, **chưa đo**: ghi "đo bằng `ls -l` sau lần dọn đầu"); các snapshot đã bị xóa trước thay đổi này (trên kho app: 14 bản) không khôi phục được; `CORS_ORIGINS`; `/doc` chỉ phục vụ `raw/`; không tải được URL nội bộ.
- [ ] **Step 2: Chạy tổng kiểm:** `pytest tests/test_legal_snapshots.py tests/test_snapshots_stage.py tests/test_legal_discovery.py tests/test_watch_detect.py tests/test_netguard.py tests/test_server_docs.py tests/test_server_ingest_flow.py tests/test_server_hardening.py tests/test_server_bind.py tests/test_w05_api.py tests/test_legal_upload_api.py tests/test_legal_review_api.py -q` — Expected: tất cả PASS (ghi số liệu).
- [ ] **Step 3: Commit** `docs(team-4.2): lưu trữ lịch sử kho luật và cứng hóa server (Đợt 0)`.
