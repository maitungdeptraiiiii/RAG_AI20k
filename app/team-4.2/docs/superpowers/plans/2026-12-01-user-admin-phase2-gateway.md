# Đợt 2 — Cổng duy nhất, một phiên bản phục vụ — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mọi thay đổi kho luật (upload, /review, CLI, vbpl, đề xuất gói) đi qua MỘT cổng `apply_change`: dựng bản nháp → diff mức phiên bản điều khoản → tác động chạy thử → cổng tự động → phát hành + release trong cùng bước. Con trỏ `RELEASE` là phiên bản phục vụ duy nhất.

**Architecture:** `rag/watch/gateway.py` (mới) giữ `apply_change` + áp dụng/từ chối tay mục bị giữ. `SnapshotManager` chỉ công bố khi có `GatewayRecord`. Change set là JSON (`type` + `args`) dựng lại được hàm ghi qua registry `ctx.builders`. `ReleaseManager` luôn được mở (server, CLI), không phụ thuộc `W05_ENABLED`.

**Tech Stack:** Python 3.12, SQLite (`workflow.sqlite`, `snapshots/index.sqlite`), filelock, Starlette (`ui/`), pytest. Chạy test từ `app/team-4.2`: `.venv/Scripts/python.exe -m pytest <file> -q`. KHÔNG chạy toàn bộ test suite (RAM/đĩa hẹp); chỉ các file liên quan.

**Spec:** `docs/superpowers/specs/2026-12-01-user-admin-law-update-design.md` §3 (cổng tự động) và §4 Đợt 2. Spec là thẩm quyền; plan này lập luận từ đó.

## Global Constraints

- Không có duyệt tay mặc định: thay đổi qua cổng thì tự áp dụng; không qua → mục `held` ("cần Admin xử lý"), KHÔNG áp dụng, kho/CURRENT/RELEASE không đổi. `LAW_AUTO_APPLY=0` → mọi thay đổi `held` với lý do "chế độ duyệt tay".
- Cổng tự động (spec §3): (1) mọi thao tác MỚI hoặc ĐỔI so với bản đang phục vụ đều `auto_accepted`/`approved`, không `pending`, không phiên bản `conflicted`, không thiếu luật đích; (2) cổng truy xuất 22 câu (`probe_gate`) cho đổi luật, cổng rule (`rule_gate`) cho đổi gói; (3) kiểm hợp lý nguồn: text rỗng / mất quá nửa số Điều / không đọc được Điều ⇒ giữ; (4) số thao tác đổi > `W_AUTO_MAX_OPS` (mặc định `40`) ⇒ giữ; (5) gói rule do LLM đề xuất tự áp dụng chỉ khi qua cổng rule, gắn nhãn `"tự động, chưa người xem"`.
- Máy trạng thái mục `law_change`: `detected → analyzing → applied | held → (Admin áp dụng | từ chối) → rolled_back`; mỗi chuyển ghi audit (đã có trong `WorkflowStore.transition`). Trạng thái cũ (`approved`, `published`, `blocked`) giữ trong bảng TRANSITIONS chỉ để đọc dữ liệu cũ.
- `SnapshotManager.publish` bắt buộc `GatewayRecord`; ghi ngoài cổng bị chặn và báo (`GatewayRequiredError`), KHÔNG tự nhận (`adopt_external` bị xóa).
- Khởi động / migration kho là "release hệ thống" (`reason="system:<lý do>"`) có trong lịch sử release.
- Digest = sha256 của JSON chuẩn hóa (`sort_keys`) của `{"diff": …, "impact": …}`; lưu cùng mục (`payload["digest"]`).
- Bản nháp (staging) của mục `held` không giữ lại: giữ **change set serialize** và dựng lại khi cần. `mark_interrupted` / `cleanup` không được xóa dữ liệu của mục chờ (không còn staging nào chờ, nên chỉ cần không phụ thuộc staging).
- Release tạo trong CÙNG bước với công bố: lỗi giữa chừng → hoàn con trỏ `CURRENT` về snapshot trước, snapshot mới đánh `failed`.
- Chuỗi người dùng thấy: tiếng Việt có dấu. Không thêm regex/heuristic mới ngoài những gì task nêu.
- Đăng nhập / phân quyền là demo: không review sâu; route W05 giữ nguyên tên, chỉ đổi hành vi.
- Commit kết thúc bằng `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Không push.

## Review Focus

Các tình huống spec ngầm đòi hỏi, mỗi dòng có test ở task sở hữu:
1. Thay đổi KHÔNG qua cổng (vd. 41 thao tác, thao tác `pending`) → mục `held`, `CURRENT`/`RELEASE` không đổi, không còn snapshot `validated` mồ côi (Task 5).
2. `CURRENT` dịch trong lúc mục `held` chờ Admin: áp dụng tay dựng lại; digest khác → vẫn `held`, không công bố thứ Admin chưa thấy (Task 5).
3. Lỗi giữa công bố snapshot và tạo release: `CURRENT` và `RELEASE` vẫn khớp nhau sau đó (Task 3).
4. Ghi trực tiếp `snapshots.write` / `publish` khi đã gắn cổng: bị từ chối; lệch con trỏ được báo chứ không tự nhận (Task 3, 7).
5. Cùng mục áp dụng hai lần (bấm đúp, hai tiến trình): lần hai không tạo release thứ hai (Task 5).
6. `LAW_AUTO_APPLY=0` giữ mọi thứ; Admin áp dụng tay vẫn chạy được và ghi `override` (Task 5, 6).

## Cấu trúc file

| File | Việc |
|---|---|
| `src/rag/watch/changeset.py` (mới) | `ChangeSet`, registry dựng hàm ghi |
| `src/rag/watch/diffs.py` (mới) | `version_diff`, digest |
| `src/rag/watch/auto_gates.py` (mới) | cổng 1, 3, 4 + cấu hình env |
| `src/rag/watch/gateway.py` (mới) | `apply_change`, `apply_held`, `reject_held`, `GatewayResult` |
| `src/rag/watch/impact.py` | sửa `changes_between`; tách `plan_impact` (chạy thử) khỏi `compute_impact` |
| `src/rag/legal/snapshots.py` | `GatewayRecord`, `bind_gateway`, `publish(record)`, `unpublish` |
| `src/rag/watch/releases.py` | `publish_release` (công bố + release một bước), release hệ thống, `drift()` |
| `src/rag/watch/store.py` | TRANSITIONS `law_change` mới |
| `src/rag/watch/__init__.py` | bỏ `adopt_external`; `W05Context.builders`; `open_context` luôn gắn cổng |
| `src/rag/watch/law_flow.py`, `detect.py`, `pack_change.py`, `monitor.py`, `__main__.py` | nối vào cổng |
| `src/rag/legal/__main__.py`, `supplement.py` | CLI qua cổng |
| `ui/legal_api.py`, `ui/legal_runtime.py`, `ui/w05_api.py`, `ui/server.py` | entry point, worker, bật release luôn |
| `src/rag/temporal/log.py`, `qa.py`, `ui/contracts_api.py` | `release_id` + `legal_snapshot_id` |

---

### Task 1: Nền — sửa race kho, máy trạng thái, change set, cấu hình

**Files:**
- Create: `src/rag/watch/changeset.py`
- Modify: `src/rag/legal/snapshots.py` (`store()`), `src/rag/watch/store.py` (TRANSITIONS), `src/rag/watch/__init__.py` (`W05Context.builders`)
- Test: `tests/test_watch_changeset.py`, thêm vào `tests/test_snapshots_stage.py` và `tests/test_watch_store.py` (file có sẵn; nếu tên khác, dùng file test của `WorkflowStore` hiện có)

**Interfaces:**
- Produces:
  - `ChangeSet(type: str, args: dict)` frozen dataclass; `.to_json() -> dict`; `ChangeSet.from_json(d) -> ChangeSet`; `.describe() -> str` (nhãn tiếng Việt ngắn, vd. `"Tải lên văn bản"`).
  - `W05Context.builders: dict[str, Callable[[dict], Callable[[LegalService], Any]]]` (mặc định `{}`); `def build_fn(ctx, cs: ChangeSet) -> Callable[[LegalService], Any]` trong `changeset.py` ném `KeyError(f"Không có trình dựng cho loại thay đổi {type}")` nếu thiếu.
  - Builders có sẵn (đăng ký trong `open_context`, không cần UI): `"law_item"` (args `{"item_id"}` → dùng `_apply` của law_flow), `"supplement"` (args `{"report_path"}`), `"crawl"` (args `{"seeds": str, "max_depth": int, "raw_dir": str}`), `"build"` (args `{}` → `lambda svc: None`), `"system"` (args `{}`). Loại `"upload"` và `"review"` đăng ký ở Task 8 (cần `UploadService`).
  - TRANSITIONS `law_change`: `detected:{detected,analyzing,rejected}`, `analyzing:{applied,held}`, `held:{held,analyzing,rejected}`, `applied:{rolled_back}`, `rolled_back:set()`, `rejected:set()`, và giữ nguyên (chỉ để đọc cũ) `approved:{published,blocked}`, `blocked:{detected,rejected}`, `published:{rolled_back}`.
  - `WorkflowStore.create` chấp nhận trạng thái đầu `analyzing` cho `law_change`.

- [ ] **Step 1: Test race** — trong `tests/test_snapshots_stage.py` thêm `test_store_never_creates_empty_catalog_when_cleanup_removes_folder`: tạo manager, tạo 5 snapshot published, `cleanup(keep=1)`, rồi `store(<id cũ>)` → thư mục có lại từ archive và `documents()` bằng bản gốc (không rỗng). Thêm `test_store_unknown_dir_raises_not_empty`: xóa thủ công cả thư mục lẫn archive của một snapshot → `FileNotFoundError`, và `catalog.sqlite` KHÔNG được tạo lại ở đường dẫn đó.
- [ ] **Step 2: Run, xem fail** — `LegalStore.__init__` tạo file rỗng khi mở đường dẫn không tồn tại; sửa `SnapshotManager.store()` để kiểm tồn tại ngay trước `LegalStore(...)` (và chặn tạo trong `snap.catalog_path` khi `is_file()` false sau `_unarchive`).
- [ ] **Step 3: Test máy trạng thái** (`tests/test_watch_changeset.py::test_law_change_state_machine`): mục `law_change` tạo ở `analyzing` → `held` → `analyzing` → `applied` → `rolled_back` đều hợp lệ; `held → applied` trực tiếp ném `InvalidTransition`; `detected → approved` ném `InvalidTransition` (`approved` chỉ còn ở hàng cũ).
- [ ] **Step 4: Implement** TRANSITIONS như trên (`src/rag/watch/store.py`). Cập nhật mọi nơi dùng `transition(..., "approved")` / `"published"` / `"blocked"` của `law_change` — chúng sẽ được thay ở Task 6; tạm để test cũ trong `tests/test_watch_law_flow.py` thất bại và được viết lại ở Task 6 (ghi vào ledger).
- [ ] **Step 5: Test + implement `ChangeSet`** — `test_changeset_roundtrip`, `test_build_fn_unknown_type_raises_keyerror`, `test_build_fn_build_and_system_return_noop`, `test_build_fn_supplement_calls_import` (dùng báo cáo giả trong tmp_path; không đụng mạng).
- [ ] **Step 6: Run** `tests/test_watch_changeset.py tests/test_snapshots_stage.py tests/test_watch_store*.py -q` → pass (trừ test law_flow cũ đã ghi chú).
- [ ] **Step 7: Commit** `feat(team-4.2): nền cổng thay đổi luật (change set, trạng thái mục, sửa race kho)`

---

### Task 2: `changes_between` theo phiên bản điều khoản + `version_diff` + tác động chạy thử

**Files:**
- Create: `src/rag/watch/diffs.py`
- Modify: `src/rag/watch/impact.py` (`changes_between`, tách `plan_impact`)
- Test: `tests/test_watch_diffs.py`, cập nhật `tests/test_watch_impact.py`

**Interfaces:**
- Produces:
  - `version_diff(old: LegalStore, new: LegalStore) -> list[dict]`: mỗi phần tử `{"document_key","provision_id","kind": "added"|"removed"|"changed","before": dict|None,"after": dict|None}` với `before/after = {"valid_from": iso, "valid_to": iso|None, "text_sha": sha256 hex 16 ký tự đầu, "status": verification_status}`. So theo TẬP phiên bản của mỗi `provision_id` (so `(valid_from, valid_to, text_sha)`), kể cả thay đổi phụ do `build_all` kéo theo (văn bản KHÁC văn bản vừa nạp). Bỏ qua văn bản `is_consolidated`. Kết quả sắp theo `(document_key, provision_id)`.
  - `digest_of(diff: list[dict], impact_summary: dict) -> str` (sha256 hex đầy đủ của JSON `{"diff":…, "impact":…}` với `sort_keys=True, ensure_ascii=False`).
  - `changes_between(old, new) -> list[Change]` mới: dựa trên `version_diff`; mỗi phần tử khác biệt thành một `Change(document_key, provision_id, kind, effective_from, source_key)` — `kind` lấy từ thao tác trong `new` có `source_operations` của phiên bản đó (loại thao tác), nếu không tìm được dùng `"TEXT_CHANGED"`; cộng quan hệ THAY_THE / BAI_BO mới như cũ. Phải KHÔNG phụ thuộc `operation_id`.
  - `plan_impact(ctx, old: Release, new_store: LegalStore, new_day: date) -> dict` (không ghi vào `ctx.ws`): trả `{"touches": [Touch.to_json…], "contracts": [{"contract_id","filename","rule_keys":[…]}], "unchecked": [...], "expired": [...], "changes": int}` — cùng logic chọn hợp đồng như `compute_impact` nhưng không tạo/gộp mục. `compute_impact` giữ nguyên chữ ký, gọi `plan_impact` rồi ghi.

- [ ] **Step 1: Test lỗi pending→approved** (`tests/test_watch_impact.py::test_changes_between_sees_pending_becoming_approved`): kho A có thao tác `pending` (id X), kho B cùng thao tác (cùng id) đã `approved` kèm phiên bản điều khoản mới → `changes_between(A, B)` có đúng một `Change` cho điều đó (trước đây rỗng vì `op_id` đã có ở A). Chạy → fail.
- [ ] **Step 2: Test `version_diff`** (`tests/test_watch_diffs.py`): `test_added_changed_removed_versions`, `test_secondary_change_in_other_document_is_listed` (nạp văn bản sửa đổi → điều của luật đích đổi phiên bản → xuất hiện dòng cho luật đích), `test_identical_stores_empty`, `test_digest_stable_and_sensitive` (đổi một ký tự text → digest khác; đảo thứ tự khóa → digest như cũ).
- [ ] **Step 3: Implement** `version_diff` bằng `store.provisions_all()`/API hiện có của `LegalStore` (đọc `store.py` để chọn hàm liệt kê phiên bản; nếu chưa có hàm liệt kê mọi phiên bản của một văn bản, dùng `versions(document_key)` theo từng văn bản). Không đọc text từng file nặng: dùng `ProvisionVersion.text`.
- [ ] **Step 4: Implement** `changes_between` mới và `plan_impact`; refactor `compute_impact` dùng chung phần chọn hợp đồng. Giữ `Touch`, `Change`, `touched_rules` như cũ.
- [ ] **Step 5: Test `plan_impact`** (`test_plan_impact_writes_nothing`): đếm `ctx.ws.list()` trước/sau, bằng nhau; có ít nhất một hợp đồng bị chạm trong ca mẫu của `tests/test_watch_impact.py`.
- [ ] **Step 6: Run** `tests/test_watch_diffs.py tests/test_watch_impact.py tests/test_watch_chain.py -q` → pass.
- [ ] **Step 7: Commit** `feat(team-4.2): diff mức phiên bản điều khoản, tác động chạy thử, sửa changes_between`

---

### Task 3: Chặn ghi ngoài cổng, release hệ thống, công bố + release một bước *(review kỹ)*

**Files:**
- Modify: `src/rag/legal/snapshots.py`, `src/rag/watch/releases.py`, `src/rag/watch/__init__.py`, `src/rag/watch/law_flow.py` + `pack_change.py` + `monitor.py` (chỉ các chỗ gọi `adopt_external` → thay bằng kiểm lệch)
- Test: `tests/test_gateway_guard.py` (mới); sửa các test dùng `adopt_external`

**Interfaces:**
- Produces trong `snapshots.py`:
  - `@dataclass(frozen=True) GatewayRecord(item_id: str, digest: str, token: object)` — chỉ tạo qua `SnapshotManager.issue_record(item_id, digest)`.
  - `class GatewayRequiredError(RuntimeError)`.
  - `SnapshotManager.bind_gateway() -> None` (bật chế độ chặn; idempotent); thuộc tính `gateway_bound: bool`.
  - `SnapshotManager.issue_record(item_id: str, digest: str) -> GatewayRecord` (ném `GatewayRequiredError` nếu chưa `bind_gateway`).
  - `publish(snapshot_id, record: GatewayRecord | None = None) -> Snapshot`: nếu `gateway_bound` và `record` thiếu / sai token → `GatewayRequiredError`. Chưa bind (test thuần SnapshotManager) → như cũ.
  - `write(...)` cũng ném `GatewayRequiredError` khi đã bind (mọi đường gọi trong prod phải đi cổng). `restore(...)` nhận `record` tương tự (rollback do `ReleaseManager` cấp).
  - `SnapshotManager.unpublish(snapshot_id, back_to: str, reason: str) -> None`: ghi lại `CURRENT = back_to`, đánh `snapshot_id` `failed` với `reason` (dùng cho hoàn tác; chỉ gọi dưới khóa ghi).
  - Ghi sổ lịch sử: bản ghi `GatewayRecord` được lưu vào cột mới `snapshots.gateway_item`/`gateway_digest` (thêm cột bằng `ALTER TABLE` an toàn khi đã tồn tại) khi `publish` thành công.
- Produces trong `releases.py`:
  - `ReleaseManager.publish_release(staged_id: str, *, pack_set_id: str, gate_report: dict | None, reason: str, actor: str, record: GatewayRecord) -> Release`: dưới khóa ghi của SnapshotManager: `publish(staged_id, record)` rồi `create(...)`; nếu `create` hoặc bước giữa ném lỗi → `snapshots.unpublish(staged_id, back_to=<CURRENT trước>, reason=...)` và con trỏ `RELEASE` không đổi, rồi ném lại lỗi. Gọi dưới `ctx.releases.lock()`.
  - `ReleaseManager.record_system(reason: str) -> Release | None`: nếu `CURRENT` ≠ snapshot của release hiện hành VÀ snapshot hiện hành có `reason` ∈ {`bootstrap`, `migration`} (hoặc bắt đầu bằng `system:`) → tạo release `system:<reason>`; trả None nếu không lệch hoặc lệch không do hệ thống.
  - `ReleaseManager.drift() -> dict | None`: lệch KHÔNG do hệ thống → `{"current": <snapshot_id>, "release_snapshot": <id>, "reason": <reason snapshot đó>, "actor": ...}`; không lệch → None. Không tạo release.
  - `ReleaseManager.rollback(...)` dùng `snapshots.restore(..., record=snapshots.issue_record(f"rollback:{to_release_id}", digest))`.
  - `ReleaseManager.__init__` gọi `snapshots.bind_gateway()`. `activate()` gọi `record_system(...)` trước khi trả release.
- `adopt_external` bị XÓA khỏi `rag.watch`; `__all__` cập nhật. Chỗ gọi cũ (law_flow, pack_change, monitor) thay bằng:  
  `drift = ctx.releases.drift(); if drift: raise DriftError(...)` với `class DriftError(RuntimeError)` trong `releases.py` (thông báo tiếng Việt nêu snapshot lệch và cách xử lý: rollback về một bản phát hành để quay lại trạng thái nhất quán).

- [ ] **Step 1: Test chặn** (`tests/test_gateway_guard.py`): `test_write_after_bind_raises`, `test_publish_without_record_raises`, `test_publish_with_foreign_token_raises`, `test_unbound_manager_still_writes_like_before`.
- [ ] **Step 2: Test công bố + release một bước**: `test_publish_release_creates_release_and_moves_current`; `test_failure_in_create_rolls_current_back` (monkeypatch `ReleaseManager.create` ném `RuntimeError`) → `CURRENT` về snapshot cũ, snapshot mới `failed`, `RELEASE` không đổi, rồi một `publish_release` kế tiếp thành công.
- [ ] **Step 3: Test lệch**: `test_drift_reported_not_adopted` (ghi ngoài bằng `SnapshotManager` chưa bind trên cùng thư mục, rồi `ReleaseManager.drift()` có giá trị, `list()` release không tăng); `test_system_migration_becomes_system_release` (snapshot `reason="migration"` → `record_system` tạo release `system:migration`).
- [ ] **Step 4: Implement** theo Interfaces. `GatewayRecord.token` là một `object()` sinh một lần trong `bind_gateway`; so sánh bằng `is`.
- [ ] **Step 5: Cập nhật test cũ** dùng `adopt_external` (`tests/test_watch_releases.py`, `test_watch_chain.py`, `test_watch_law_flow.py`): thay bằng kiểm `drift()` / `record_system`. Các test của `law_flow` dựa vào approve cũ sẽ viết lại ở Task 6 (ghi ledger, bỏ qua tạm bằng `pytest.mark.skip(reason="Task 6")` có lý do ghi rõ).
- [ ] **Step 6: Run** `tests/test_gateway_guard.py tests/test_snapshots_stage.py tests/test_legal_snapshots.py tests/test_watch_releases.py -q` → pass.
- [ ] **Step 7: Commit** `feat(team-4.2): công bố chỉ qua bản ghi cổng, release hệ thống, hoàn tác khi lỗi giữa chừng`

---

### Task 4: Cổng tự động 1, 3, 4 + cấu hình

**Files:**
- Create: `src/rag/watch/auto_gates.py`
- Test: `tests/test_watch_auto_gates.py`

**Interfaces:**
- Produces:
  - `auto_apply_enabled() -> bool` (`LAW_AUTO_APPLY` khác `"0"`); `max_ops() -> int` (`W_AUTO_MAX_OPS` int, mặc định 40; giá trị sai → 40).
  - `@dataclass(frozen=True) GateFinding(gate: str, ok: bool, reason: str, detail: dict)` với `gate ∈ {"ops","source","size","probes","rules","mode"}`.
  - `check_ops(old: LegalStore, new: LegalStore) -> GateFinding` — thao tác mới/đổi (so `operation_id` + `review_status` giữa hai kho) phải đều `auto_accepted`/`approved`; không có `pending`; không có phiên bản `conflicted` mới trong `new` (so với `old`); mọi thao tác nhận có `target_document_key` có trong `new`. `detail = {"pending": [...], "conflicted": [...], "missing_target": [...]}` (cắt tối đa 20 id).
  - `check_source(old: LegalStore, new: LegalStore, document_keys: Iterable[str]) -> GateFinding` — cho từng văn bản đã nạp/đổi trong `new`: file text tồn tại và không rỗng; có ít nhất một Điều (`parse_structure`); số Điều ≥ nửa số Điều bản trước trong `old` (nếu có). Dùng lại `_article_count` của `detect.py` (đưa sang `auto_gates` hoặc import, không nhân bản logic).
  - `check_size(diff: list[dict], new: LegalStore, old: LegalStore) -> GateFinding` — số thao tác mới/đổi > `max_ops()` ⇒ không đạt; `detail = {"ops": n, "limit": limit}`.
  - `check_mode() -> GateFinding` — `LAW_AUTO_APPLY=0` ⇒ `ok=False`, `reason="Chế độ duyệt tay (LAW_AUTO_APPLY=0)"`.

- [ ] **Step 1: Tests** — cho mỗi hàm: ca đạt và ca không đạt, dùng kho nhỏ dựng bằng helper có sẵn của `tests/test_watch_*` (đọc `tests/legal_corpus.py`): `test_ops_gate_blocks_pending`, `test_ops_gate_blocks_conflicted_version`, `test_ops_gate_blocks_missing_target`, `test_source_gate_blocks_empty_text`, `test_source_gate_blocks_lost_more_than_half_articles`, `test_size_gate_blocks_41_ops_passes_40` (đặt `W_AUTO_MAX_OPS` qua monkeypatch), `test_mode_gate_respects_env`, `test_max_ops_bad_value_defaults_to_40`.
- [ ] **Step 2: Implement** theo Interfaces; không thêm heuristic ngoài nêu. Mọi `reason` tiếng Việt, nêu số lượng cụ thể (vd. `"Có 3 thao tác chờ duyệt"`).
- [ ] **Step 3: Run** `tests/test_watch_auto_gates.py -q` → pass.
- [ ] **Step 4: Commit** `feat(team-4.2): cổng tự động cho thay đổi luật (thao tác, nguồn, số lượng, chế độ)`

---

### Task 5: Cổng duy nhất `apply_change` *(review kỹ, model mạnh)*

**Files:**
- Create: `src/rag/watch/gateway.py`
- Modify: `src/rag/watch/__init__.py` (xuất `apply_change`, `apply_held`, `reject_held`, `GatewayResult`)
- Test: `tests/test_watch_gateway.py`

**Interfaces:**
- Consumes: `ChangeSet`/`build_fn` (Task 1), `version_diff`/`digest_of`/`plan_impact` (Task 2), `ReleaseManager.publish_release`/`drift` + `SnapshotManager.issue_record`/`stage`/`discard` (Task 3), `auto_gates` (Task 4), `run_probes`/`probe_gate`/`write_report` (có sẵn), `ctx.on_published`.
- Produces:
  ```python
  @dataclass(frozen=True)
  class GatewayResult:
      status: Literal["applied", "held", "error"]
      item: Item                     # mục law_change sau xử lý
      release: Release | None        # có khi applied
      snapshot_id: str | None        # snapshot đã công bố (applied)
      findings: list[GateFinding]    # kết quả mọi cổng đã chạy (kể cả đạt)
      error: str | None

  def apply_change(ctx: W05Context, change_set: ChangeSet, *, source: str, actor: str,
                   item_id: str | None = None, progress=None) -> GatewayResult
  def apply_held(ctx: W05Context, item_id: str, *, actor: str, digest: str, note: str) -> GatewayResult
  def reject_held(ctx: W05Context, item_id: str, *, actor: str, reason: str) -> Item
  ```
  `source ∈ {"upload","review","cli:crawl","cli:build","cli:supplement","vbpl","pack"}`.
- Hành vi `apply_change`:
  1. Dưới `ctx.releases.lock()` (không chờ; `BusyError` thoát lên cho người gọi). `drift()` có giá trị → `DriftError`.
  2. Mục: `item_id` truyền vào (mục `detected` do `run_detection` tạo) hoặc tạo mới `law_change` ở `analyzing` với `payload={"source","change_set": cs.to_json(),"base_snapshot_id": CURRENT}`; mục `detected` → `analyzing`.
  3. `fn = build_fn(ctx, cs)`; `staged = ctx.snapshots.stage(f"gateway:{source}:{item_id}", actor, fn, progress=progress)`. `ValueError`/`KeyError` của `fn` (lỗi nghiệp vụ) → mục `held` (lý do = thông điệp lỗi), `status="error"` (kho không đổi).
  4. `diff = version_diff(old_store, staged_store)`; `impact = plan_impact(...)`; `digest = digest_of(diff, impact_summary)` (tóm tắt chỉ gồm `touches` rule_key + `contracts` id/rule_keys, đã sắp xếp). Ghi `diff`, `impact`, `digest`, `base_snapshot_id` vào `payload` của mục (một `transition` giữ nguyên trạng thái `analyzing`, `action="analyze"`).
  5. Cổng theo thứ tự: `check_mode` → `check_ops` → `check_source` → `check_size` → probes (`probe_gate`, như `law_flow._stage_gate_publish`; `changed` = văn bản trong diff) và báo cáo qua `write_report`. Chạy HẾT các cổng (để Admin thấy mọi lý do), lưu `findings` vào payload (`payload["gates"]`).
  6. Có cổng không đạt → `ctx.snapshots.discard(staged)`, mục `held` kèm `reason` gộp các lý do, `status="held"`. KHÔNG có staging mồ côi.
  7. Đạt → `record = snapshots.issue_record(item_id, digest)`; `release = ctx.releases.publish_release(staged, pack_set_id=<hiện hành>, gate_report=…, reason=f"law:{item_id}", actor=actor, record=record)`; mục `applied` (`release_id`); rồi `ctx.on_published(old_release, release)`. Lỗi trong `on_published` KHÔNG làm mục hết `applied` (đã có `after_release` tự bắt lỗi) nhưng ghi vào audit.
  8. `StaleStagingError` ở bước công bố → dựng lại đúng MỘT lần (từ bước 3); digest khác lần đầu → `held`, lý do `"Kho luật đổi trong lúc xử lý"`.
- Hành vi `apply_held(ctx, item_id, actor, digest, note)`: mục phải `held`; `note` không rỗng; dựng lại từ `payload["change_set"]` trên `CURRENT` hiện tại; tính `digest` mới; ≠ `digest` truyền vào (Admin đã xem) → mục `held` giữ nguyên, payload cập nhật diff/impact/digest mới + `payload["digest_changed"]=True`, `status="held"`; trùng → chạy cổng, KHÔNG phải cổng nào cũng chặn: kết quả cổng ghi vào `payload["override"]=[gate…]` (các cổng không đạt) rồi công bố như bước 7 với `action="admin_apply"`, audit ghi `reason=note`. Hai lần gọi liên tiếp cho cùng mục: lần hai thấy mục `applied` → `ValueError("Mục đã được áp dụng")`, không tạo release.
- `reject_held`: `held → rejected` (`action="reject"`, lý do bắt buộc).

- [ ] **Step 1: Test đường đạt** (`tests/test_watch_gateway.py::test_clean_change_applies_and_creates_release`): change set `build` + một `supplement` nạp văn bản hợp lệ (dùng kho/corpus của test_watch_law_flow); kỳ vọng `status=="applied"`, `ctx.releases.current().release_id == result.release.release_id`, `snapshots.current().snapshot_id == result.snapshot_id`, mục `applied` có `payload["digest"]`, audit có `analyze`/`publish`.
- [ ] **Step 2: Test giữ** — `test_pending_op_is_held_and_store_unchanged`, `test_41_ops_held_40_applied` (đặt `W_AUTO_MAX_OPS`), `test_empty_source_text_held`, `test_probe_regression_held`, `test_auto_apply_off_holds_everything`; mỗi test khẳng định `CURRENT`, `RELEASE` không đổi và `snapshots.list()` không có snapshot `validated`/`building`.
- [ ] **Step 3: Test áp dụng tay** — `test_apply_held_with_matching_digest_publishes_and_records_override`, `test_apply_held_after_current_shifted_same_digest_applies`, `test_apply_held_digest_changed_stays_held_with_new_digest`, `test_apply_held_twice_creates_one_release`, `test_reject_held_requires_reason`.
- [ ] **Step 4: Test lỗi** — `test_business_error_in_fn_is_held_error`, `test_release_failure_rolls_pointer_back` (monkeypatch `ReleaseManager.create`), `test_drift_blocks_gateway`.
- [ ] **Step 5: Implement** `gateway.py` theo Interfaces + hành vi. Dùng lại `law_flow._cached_base_probes` cho `base` probes (đưa hàm sang `gates.py` nếu import vòng).
- [ ] **Step 6: Run** `tests/test_watch_gateway.py tests/test_gateway_guard.py tests/test_watch_auto_gates.py tests/test_watch_diffs.py -q` → pass.
- [ ] **Step 7: Commit** `feat(team-4.2): cổng duy nhất apply_change (diff, tác động chạy thử, cổng tự động, held, áp dụng tay)`

---

### Task 6: Nối luồng luật W05 vào cổng (detect, duyệt tay, API)

**Files:**
- Modify: `src/rag/watch/detect.py`, `src/rag/watch/law_flow.py`, `ui/w05_api.py`, `src/rag/watch/__main__.py`, `contract-studio/src/live/w05.ts` + `contract-studio/src/live/ChangeDesk.tsx` (chỉ đổi nhãn trạng thái mới để danh sách không trống; giao diện đầy đủ ở Đợt 5)
- Test: viết lại `tests/test_watch_law_flow.py`, cập nhật `tests/test_watch_detect.py`, `tests/test_w05_api.py`

**Interfaces:**
- Consumes: Task 5.
- Produces:
  - `law_flow.edit_law_change` giữ chữ ký; chấp nhận mục `held` hoặc `detected` (giữ nguyên `held`; không đổi trạng thái khác). `approve_law_change` XÓA; thay bằng `law_flow.apply_law_change(ctx, item_id, *, actor, note, digest) -> Item` (gọi `apply_held`) và `reject_law_change` giữ (nay gọi `reject_held` cho `held`, `ws.transition(...,"rejected")` cho `detected`).
  - `detect.run_detection(...)` nhận thêm `ctx: W05Context | None = None`; khi có `ctx` và `auto_apply_enabled()`, mỗi mục `law_change` mới (không phải `source_error`) được đưa vào `apply_change(ctx, ChangeSet("law_item", {"item_id": it.item_id}), source="vbpl", actor="system", item_id=it.item_id)`; lỗi `BusyError`/`DriftError` không làm hỏng lần quét (ghi `errors` + audit). Kết quả trả thêm `"applied": [item_id…]`, `"held": [item_id…]`.
  - Builder `"law_item"` (đăng ký trong `open_context`): dựng `fn` từ `law_flow._apply(item, actor, note, now)` — đọc lại mục từ `ctx.ws` theo `item_id` (nên `edits` của Admin cũng được áp dụng khi dựng lại).
  - `w05_api`: `POST /api/w05/items/{id}/approve` body `{"actor"?, "note", "digest"}` → `apply_law_change`; `reject` như cũ; JSON mục trả về có `payload` gồm `gates`, `digest`, `diff`, `impact`. Trường `digest` thiếu ⇒ 400 "Cần digest của bản đã xem". `detect` trả `applied`/`held`.
  - CLI `python -m rag.watch approve <id> --note … --digest …` và `detect` in danh sách `applied`/`held`.
  - Mục `held` chứa `payload["gates"]` (danh sách `GateFinding` dạng dict) để Đợt 5 hiển thị.
  - Nhãn UI tối thiểu: trong `ChangeDesk.tsx` ánh xạ `analyzing→"Đang phân tích"`, `applied→"Đã tự áp dụng"`, `held→"Cần Admin xử lý"`, `rolled_back→"Đã rollback"`; nút "Duyệt" của mục `held` gọi `approve` kèm `digest` đang hiển thị; sao chép nhãn cũ cho dữ liệu cũ.

- [ ] **Step 1: Viết lại test law_flow** — bỏ test duyệt cũ; thêm `test_detect_applies_clean_law_change_automatically`, `test_detect_holds_conflicting_law_change`, `test_edit_then_apply_held_uses_edits` (sửa `op_decisions` → áp dụng tay → thao tác `approved` trong kho), `test_reject_held_changes_nothing`, `test_apply_law_change_requires_digest`.
- [ ] **Step 2: Test API** — `tests/test_w05_api.py`: `test_approve_requires_digest_and_applies_held`, `test_detect_endpoint_reports_applied_and_held`; dùng `AsPrincipal`/`login_client` có sẵn trong `tests/auth_helpers.py` (Admin).
- [ ] **Step 3: Implement** theo Interfaces; bỏ `pytest.mark.skip` ở Task 3 nếu còn.
- [ ] **Step 4: Frontend** — sửa `ChangeDesk.tsx`/`w05.ts`; chạy `npm run test -- --run src/live` trong `contract-studio` (chỉ file liên quan) và `npm run build` không lỗi kiểu.
- [ ] **Step 5: Run** `tests/test_watch_law_flow.py tests/test_watch_detect.py tests/test_w05_api.py tests/test_w05_access.py -q` → pass.
- [ ] **Step 6: Commit** `feat(team-4.2): phát hiện luật tự áp dụng qua cổng, Admin áp dụng/từ chối mục bị giữ`

---

### Task 7: Đề xuất gói rule qua cổng, rollback đánh dấu `rolled_back`

**Files:**
- Modify: `src/rag/watch/pack_change.py`, `src/rag/watch/monitor.py`, `src/rag/watch/__init__.py` (`_after_release`), `src/rag/watch/store.py` (nếu cần cho `pack_change`)
- Test: `tests/test_watch_pack_change.py` (file có sẵn hoặc tên tương ứng), `tests/test_watch_chain.py`, `tests/test_watch_monitor*.py`

**Interfaces:**
- Produces:
  - `pack_change.create_pack_changes(ctx, touches, release)` — sau khi tạo mục `proposed` hợp lệ (không lỗi tự kiểm, có `proposal`), nếu `auto_apply_enabled()` thì gọi `auto_apply_pack_change(ctx, item_id) -> Item`; mục `payload["auto"]=True` và `payload["label"]="tự động, chưa người xem"`. Lỗi `BusyError`/`DriftError` → giữ nguyên `proposed`.
  - `auto_apply_pack_change(ctx, item_id) -> Item` dưới `ctx.releases.lock()`: dựng bộ gói mới, `rule_gate`; đạt → tạo release (cùng snapshot, gói mới), `ctx.on_published`, mục `published` (giữ tên trạng thái `published` cho `pack_change`, không đổi máy trạng thái của loại này); không đạt → mục `blocked` với báo cáo như cũ (không áp dụng). Phần dùng chung với `approve_pack_change` (nút Admin) tách thành một hàm, KHÔNG nhân đôi.
  - `after_release` nhánh rollback: mọi mục `law_change` ở `applied` có `release_id` mới hơn bản đích → `rolled_back` (`action="rollback"`, `reason` nêu bản đích); tiếp tục đóng phụ lục/cảnh báo như cũ.
  - `monitor.monitor_summary` thêm `held`: số mục `law_change` đang `held`, và `drift` (kết quả `ctx.releases.drift()` hoặc None); `auto_applied`: số mục `applied` 7 ngày qua.

- [ ] **Step 1: Test** — `test_pack_proposal_auto_applies_when_rule_gate_passes_and_is_labeled`, `test_pack_proposal_blocked_when_rule_gate_fails_no_release`, `test_auto_off_leaves_proposal_for_admin`, `test_rollback_marks_applied_law_changes_rolled_back`, `test_monitor_summary_reports_held_and_drift`.
- [ ] **Step 2: Implement** theo Interfaces. Không gọi LLM mới; dùng `propose_period`/`self_check` hiện có.
- [ ] **Step 3: Run** `tests/test_watch_pack_change.py tests/test_watch_chain.py tests/test_watch_monitor.py tests/test_watch_releases.py -q` → pass (tên file thực tế: `ls tests | grep watch`).
- [ ] **Step 4: Commit** `feat(team-4.2): đề xuất gói rule tự áp dụng khi qua cổng rule; rollback đánh dấu mục đã áp dụng`

---

### Task 8: Điểm vào — upload, /review, CLI, server luôn có release

**Files:**
- Modify: `ui/legal_api.py`, `ui/legal_runtime.py`, `ui/w05_api.py`, `ui/server.py`, `src/rag/legal/__main__.py`, `src/rag/legal/supplement.py`, `src/rag/legal/upload/*` (chỉ trạng thái bản nháp `held`), `src/rag/watch/__init__.py` (`open_context` nhận builders bổ sung)
- Test: `tests/test_legal_upload_api.py`, `tests/test_legal_review_api.py`, `tests/test_legal_runtime.py`, `tests/test_legal_supplement.py`, `tests/test_legal_discovery.py` (phần CLI), thêm `tests/test_entrypoints_gateway.py`

**Interfaces:**
- Consumes: Task 5 (`apply_change`), Task 3 (`bind_gateway`).
- Produces:
  - `legal_api.LegalBackend` mở `W05Context` NGAY khi dựng backend (`open_context(data_dir, llm_factory=…, contracts=…, snapshots=self.snapshots)`), đăng ký builders `"upload"` (args `{"upload_id"}` → `self._apply_fn(upload_id)`) và `"review"` (args `{"review_id","action","reviewer","note","corrected_fields"}` → `lambda svc: svc.decide(ReviewDecision(...))`). `w05_api.CONFIG.context` trả đúng ctx này (một ctx duy nhất cho cả server).
  - `WriteWorker.submit(kind, ref, actor, change_set: ChangeSet)`; `_write` gọi `apply_change(ctx, change_set, source=kind, actor=actor, progress=progress)`; ánh xạ: `applied` → như `done`; `held` → trạng thái việc mới `"held"` (terminal) với `result={"item_id": …, "reasons": […]}`; `error` → `failed`. Bản nháp upload: thêm `d.state="held"`, `d.error` = lý do tiếng Việt kèm mã mục (`"Đang chờ Admin xử lý (mục law_change-0007): …"`); `UploadService`/`Draft` chấp nhận trạng thái này (không thể "retry" khi `held`; Admin xử lý ở trang Thay đổi luật).
  - Ghi chỉ mục: worker chỉ dựng runtime khi `applied`. `WriteWorker.reindex(force: bool = False)`; công việc `reindex` không-force bị bỏ qua (`done`) nếu `holder.get().snapshot_id` đã là `CURRENT`; `POST /api/legal/reindex` dùng `force=True`. Hook `on_published` của W05 gọi `reindex()` không-force (không dựng chỉ mục hai lần).
  - `ui/server.py::_configure_w05`: luôn gọi `w05_api.enable(...)` (bỏ `return` khi thiếu `W05_ENABLED`); `W05_ENABLED=1` chỉ còn điều khiển luồng quét theo lịch (`start_watcher`) và biến demo. `contracts_api.CONFIG.release_id/prepare` luôn được gán.
  - CLI `python -m rag.legal crawl|build|import-supplement` mở `open_context` (llm/contracts giả không dùng) rồi gọi `apply_change` với `ChangeSet("crawl"|"build"|"supplement", …)`; in JSON gồm `status`, `item_id`, `snapshot_id` (nếu applied), `reasons` (nếu held), `digest`. `held` → exit code 3 và thông điệp tiếng Việt chỉ ra trang / lệnh `python -m rag.watch approve`.
  - `snapshots.mark_interrupted()` giữ nguyên; thêm `WorkflowStore`/gateway khởi động: mục `law_change` ở `analyzing` còn sót (tiến trình chết) → `held` với `reason="Bị dừng giữa chừng"` (gọi một lần ở `open_context`).
  - `/review` `handle_review_decision` tạo `ChangeSet("review", …)`; nhận `reviewer` từ phiên đăng nhập khi có (`request.scope["principal"].username`), body chỉ làm dự phòng.

- [ ] **Step 1: Test upload** — `test_upload_submit_goes_through_gateway_and_creates_release` (kiểm `ctx.releases.current().snapshot` = snapshot của bản nháp), `test_upload_with_conflict_is_held_not_published` (bản nháp `held`, CURRENT không đổi), cập nhật các test upload hiện có nếu chúng khẳng định `snapshots.write`.
- [ ] **Step 2: Test review + reindex** — `test_review_decision_goes_through_gateway`, `test_hook_reindex_is_skipped_when_runtime_already_current`, `test_manual_reindex_force_rebuilds`.
- [ ] **Step 3: Test CLI** — `test_cli_build_creates_release` (chạy `_run` với tham số giả, thư mục dữ liệu tmp), `test_cli_import_supplement_held_returns_exit_3`.
- [ ] **Step 4: Test server luôn bật release** — `test_release_manager_active_without_w05_enabled` (không đặt `W05_ENABLED`, dựng app test như `tests/test_w05_api.py` rồi `GET /api/w05/releases` (Admin) trả ít nhất release `system:`/bootstrap).
- [ ] **Step 5: Implement** theo Interfaces. Giữ nguyên route/tên API ngoài chỗ nêu.
- [ ] **Step 6: Run** các file test ở danh sách Files + `tests/test_ui_pages.py tests/test_ownership_api.py -q` → pass (các lỗi sẵn có đã biết: `test_pii_boundaries`, `test_conversation`, `test_answer_presentation`, `test_dated_agent_e2e`, `test_warehouse_migration` — không tính).
- [ ] **Step 7: Commit** `feat(team-4.2): upload, /review, CLI đi qua cổng; release luôn bật`

---

### Task 9: Một phiên bản phục vụ, ghi `release_id`/`legal_snapshot_id`, tài liệu, kiểm thử đầu-cuối

**Files:**
- Modify: `src/rag/temporal/qa.py`, `src/rag/temporal/log.py` (nếu cần), `ui/legal_runtime.py` (`LegalRuntime.release_id`), `ui/server.py` (`make_runtime`, `/api/info`), `ui/contracts_api.py`, `src/rag/legal/graph/service.py` (chỉ nếu đọc `CURRENT` thay vì snapshot của release), `docs/W05_VAN_HANH.md`, `docs/PHAN_QUYEN.md` (thêm dòng quyền của hàng "cần Admin xử lý")
- Test: `tests/test_single_served_version.py` (mới), cập nhật `tests/test_temporal_qa*.py`, `tests/test_contracts_api*.py` nơi khẳng định ghi `release_id`

**Interfaces:**
- Produces:
  - `LegalRuntime.release_id: str | None` — `make_runtime` đặt theo `ctx.releases.current().release_id` TẠI LÚC dựng cùng `snapshot_id`; `RuntimeHolder.offer` chỉ nhận runtime có `snapshot_id == ctx.releases.current().legal_snapshot_id` hoặc mới hơn (giữ quy tắc `seq`).
  - `QALog.record` entry thêm `release_id` và `legal_snapshot_id` (TemporalQA nhận `release_id` và `snapshot_id` khi khởi tạo; mặc định `None`, test cũ không đổi).
  - Mỗi lần soát hợp đồng ghi `release_id` (đã có) + `legal_snapshot_id` mới vào cùng chỗ (`contracts_api` quanh dòng ghi `"release_id": CONFIG.release_id()`): thêm `CONFIG.legal_snapshot_id` (callable), `server.py` gán từ release hiện hành.
  - `/api/info` đọc phiên bản từ release hiện hành (`release_id`, `legal_snapshot_id`; vẫn rút gọn cho User theo Đợt 1).
  - Đồ thị luật: `sync_legal_graph` dùng `ctx.releases.current().legal_snapshot_id` (không `snapshots.current()` tùy ý) — bất biến cổng bảo đảm hai giá trị trùng, nhưng ghi nhận rõ trong test.

- [ ] **Step 1: Test** `tests/test_single_served_version.py`: `test_qalog_entry_has_release_and_snapshot_ids`, `test_contract_check_records_legal_snapshot_id`, `test_info_endpoint_reports_release`, `test_runtime_release_matches_current_release_after_gateway_apply`, `test_graph_sync_uses_release_snapshot`.
- [ ] **Step 2: Test đầu-cuối** `tests/test_gateway_e2e.py`: một kịch bản: upload sạch → `applied` (release mới, chat runtime theo snapshot mới); upload có xung đột → `held` (release không đổi) → Admin `apply_held` với digest đúng → release mới; rollback về release trước → mục `rolled_back`; `LAW_AUTO_APPLY=0` → mọi thứ `held`. Dùng corpus nhỏ, không mạng, embedding giả như các test legal_runtime.
- [ ] **Step 3: Implement** theo Interfaces.
- [ ] **Step 4: Docs** — `docs/W05_VAN_HANH.md`: mục "Cổng tự động" (4 cổng, ngưỡng `W_AUTO_MAX_OPS`, công tắc `LAW_AUTO_APPLY`, hàng "cần Admin xử lý", digest, rollback, lệch con trỏ & cách xử lý); `.env.example` thêm `LAW_AUTO_APPLY=1` và `W_AUTO_MAX_OPS=40` (không có chú thích cùng dòng).
- [ ] **Step 5: Run** `tests/test_single_served_version.py tests/test_gateway_e2e.py tests/test_watch_*.py tests/test_w05_*.py tests/test_legal_runtime.py tests/test_legal_upload_api.py tests/test_legal_review_api.py tests/test_docker_config.py -q` → pass.
- [ ] **Step 6: Commit** `feat(team-4.2): một phiên bản phục vụ; ghi release_id và legal_snapshot_id; tài liệu cổng tự động`
