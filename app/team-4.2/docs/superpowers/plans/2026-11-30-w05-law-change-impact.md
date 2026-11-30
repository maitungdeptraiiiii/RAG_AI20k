# W05 — Luật đổi → hợp đồng bị ảnh hưởng → phụ lục sửa đổi: kế hoạch triển khai

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chuỗi có giám sát: phát hiện văn bản mới trên vbpl → duyệt văn bản + cổng regression → bản phát hành →
tính hợp đồng bị ảnh hưởng → đề xuất sửa gói luật (duyệt) → soát lại → nháp phụ lục (brief/outline/nháp/kiểm tra/duyệt),
có audit, monitor, rollback.

**Architecture:** Gói mới `rag.watch` (thuần Python, SQLite) điều phối các phần sẵn có: `SnapshotManager` (thêm
stage/publish/restore/pin), `discover`, `check_contract(rules_only=True, day=...)`, `compare_results`, luồng phiên bản hợp
đồng. Gói luật có phiên bản dưới dạng bản sao thư mục, chọn bằng `packs_root()` động trong `rag.rules.loader`. API
Starlette `ui/w05_api.py`, trang `#w05` trong Contract Studio.

**Tech Stack:** Python 3.12, SQLite, PyYAML, Starlette, pytest; React 19 + TypeScript (Contract Studio, Vite).

**Spec:** `app/team-4.2/docs/superpowers/specs/2026-11-29-w05-law-change-impact-design.md`

Mọi đường dẫn dưới đây tương đối với `app/team-4.2/`. Chạy test: `.venv/Scripts/python.exe -m pytest <file> -q`.
Nhánh: tạo `feat/team-4.2/w05-change-impact` từ `feat/team-4.2/w04-rules-engine` trước Task 1.

## Global Constraints

- Không thêm regex/heuristic mới để khớp hay trích; dùng hàm sẵn có (`parse_provision_id`, `quantity.grounded`,
  `llm_json.quote_ok`, `facts_map.contract_facts`). Ngoại lệ duy nhất: không có.
- Không sửa file trong `src/rag/rules/packs` lúc chạy; gói đã duyệt nằm ở `data/team-4.2/w05/packs/<set_id>/`.
- Nháp phụ lục không bao giờ được ghi vào `ContractStore`; phiên bản tạm để kiểm tra chỉ tồn tại trong bộ nhớ.
- Mọi chuyển trạng thái của một mục ghi dòng `audit` trong **cùng giao dịch** SQLite.
- Từ chối bắt buộc có lý do; mọi hành động người có `actor` không rỗng.
- Sửa nội dung một mục đã `approved` ⇒ mục về trạng thái nháp tương ứng (phải duyệt lại).
- Cảnh báo chỉ cho loại "cần hành động" và "thiếu dữ kiện"; mỗi `(release_id, contract_id, rule_key)` tối đa một cảnh báo.
- Test không gọi LLM/mạng thật: dùng LLM giả trả JSON ghi sẵn, nguồn vbpl giả.
- Văn bản hiển thị cho người dùng bằng tiếng Việt.
- Dữ liệu W05: `Settings.load().data_dir / "w05"` (= `data/team-4.2/w05`); kho luật: `Settings.load().data_dir / "legal"`.

## Review Focus

1. **Văn bản mới thay thế cả văn bản (THAY_THE / REPEAL_DOCUMENT) mà không có thao tác cấp Điều** — vẫn phải tính là
   "điều khoản bị đổi" (toàn văn bản) và khớp được `value_sources`. Test: Task 8 `test_repeal_document_touches_value_source`.
2. **Hai lần chạy phát hiện liên tiếp cùng một văn bản, kể cả sau khi người duyệt đã từ chối** — không tạo mục mới,
   không cảnh báo lại. Test: Task 6 `test_rejected_change_not_recreated`.
3. **Snapshot hiện hành đổi giữa lúc dựng staging và lúc công bố** (ai đó upload luật khác) — công bố phải từ chối, mục
   về `blocked` với lý do, không ghi đè. Test: Task 2 `test_publish_rejects_stale_parent`, Task 7 `test_law_approval_stale_parent`.
4. **Hợp đồng chưa từng soát, hoặc soát trước khi có W05 (không có `release_id`)** — không vỡ; chưa soát ⇒ bỏ qua và
   ghi vào báo cáo ảnh hưởng là "chưa soát"; không có `release_id` ⇒ coi như soát trên bản phát hành gốc. Test: Task 8
   `test_unchecked_and_legacy_contracts`.
5. **Người dùng sửa outline sau khi nháp đã viết/kiểm tra** — nháp và kết quả kiểm tra cũ phải bị xóa, nút duyệt bị
   chặn tới khi viết lại và kiểm tra lại. Test: Task 11 `test_outline_edit_invalidates_draft_and_check`.

---

## Bản đồ file

| File | Trách nhiệm |
|---|---|
| `src/rag/rules/loader.py` (sửa) | `packs_root()`, `use_packs_root()`; mặc định `root=None` đọc `packs_root()` |
| `src/rag/bridge/catalog.py`, `src/rag/contracts/classify.py`, `src/rag/rules/bench/cases.py`, `src/rag/rules/scenario.py` (sửa) | đọc gói qua `packs_root()`; bỏ cache không theo root |
| `src/rag/legal/snapshots.py` (sửa) | `stage`, `publish`, `restore`, `pin`, cleanup tôn trọng ghim |
| `src/rag/watch/__init__.py` | xuất API |
| `src/rag/watch/store.py` | `WorkflowStore`: SQLite (item, audit, watch_run, release, alert, metric), máy trạng thái |
| `src/rag/watch/releases.py` | `ReleaseManager`: bản phát hành, bộ gói, rollback |
| `src/rag/watch/gates.py` | `gates.yaml`, cổng rule, bộ truy xuất cố định, báo cáo regression |
| `src/rag/watch/detect.py` | danh sách theo dõi, nguồn vbpl/phát lại, tạo mục `law_change`/`source_error` |
| `src/rag/watch/law_flow.py` | sửa/duyệt/từ chối `law_change` → stage → cổng → công bố/`blocked` |
| `src/rag/watch/impact.py` | điều khoản bị đổi, khớp gói, hợp đồng ứng viên, mục `impact` |
| `src/rag/watch/pack_change.py` | đề xuất kỳ mới (LLM), tự kiểm, duyệt → bộ gói mới |
| `src/rag/watch/recheck.py` | soát lại `rules_only`, phân loại, cảnh báo, brief |
| `src/rag/watch/appendix.py` | brief → outline → nháp → kiểm tra → duyệt/xuất bản |
| `src/rag/watch/monitor.py` | tổng hợp số liệu monitor |
| `src/rag/watch/llm.py` | LLM thật cho W05 + ghi token/latency/lỗi vào `metric` |
| `src/rag/watch/__main__.py` | CLI `python -m rag.watch` |
| `ui/w05_api.py` (mới), `ui/server.py` (sửa), `ui/contracts_api.py` (sửa) | API + ghi `release_id` khi soát |
| `contract-studio/src/ChangeDesk.tsx`, `contract-studio/src/live/w05.ts`, `contract-studio/src/main.tsx` (sửa) | trang `#w05` |
| `scripts/w05_demo_setup.py` | bản phát hành nền demo + hợp đồng demo |
| `data/team-4.2/w05/gates.yaml`, `data/team-4.2/w05/probes.yaml` | ngưỡng + bộ truy xuất cố định (commit) |
| `docs/W05_VAN_HANH.md` | README vận hành |

---

### Task 1: Gói luật chọn được thư mục gốc lúc chạy

**Files:**
- Modify: `src/rag/rules/loader.py:17,216,814,829`, `src/rag/bridge/catalog.py:16-40`, `src/rag/contracts/classify.py:30`,
  `src/rag/rules/bench/cases.py:67`, `src/rag/rules/scenario.py:50`
- Test: `tests/test_packs_root.py`

**Interfaces:**
- Produces: `rag.rules.loader.packs_root() -> Path`; `rag.rules.loader.use_packs_root(path: Path | None) -> None`
  (None = về mặc định); context manager `rag.rules.loader.packs_root_override(path: Path)`. `load_pack`, `packs_for_kind`,
  `load_packs`, `document_kinds` nhận `root: Path | None = None` (None ⇒ `packs_root()`). `labor_pack()` và
  `scenario._catalog` cache theo `(str(root), packs)`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_override_switches_loaded_pack(tmp_path):
    src = Path(rag.rules.loader.PACKS_ROOT)
    shutil.copytree(src, tmp_path / "packs")
    pack_yaml = tmp_path / "packs" / "labor" / "pack.yaml"
    pack_yaml.write_text(pack_yaml.read_text(encoding="utf-8").replace('version: "0.1"', 'version: "9.9"'), encoding="utf-8")
    assert load_pack("labor").version == "0.1"
    with packs_root_override(tmp_path / "packs"):
        assert packs_root() == tmp_path / "packs"
        assert load_pack("labor").version == "9.9"
        assert load_catalog().version.startswith("labor@9.9/")
        assert packs_for_kind("labor_contract") == ["labor"]
    assert load_pack("labor").version == "0.1"

def test_use_packs_root_none_restores_default():
    use_packs_root(Path("x"))
    use_packs_root(None)
    assert packs_root() == PACKS_ROOT
```

- [ ] **Step 2: Chạy, xác nhận FAIL** — `pytest tests/test_packs_root.py -q` → ImportError `packs_root`.
- [ ] **Step 3: Cài đặt.** Biến module `_override: Path | None`; `packs_root()` trả `_override or PACKS_ROOT`.
  `load_catalog(path=None)` ⇒ `packs_root()/"labor"/"concepts.yaml"`, `labor_pack()` nạp từ `packs_root()` và cache theo
  root (đổi `lru_cache(maxsize=1)` thành dict theo `str(root)`). Hằng `CONTRACT_FACTS`… giữ nguyên (đọc lúc import từ
  mặc định — W05 chỉ đổi `periods`, không đổi dữ kiện).
- [ ] **Step 4: Chạy test mới + toàn bộ test gói** — `pytest tests/test_packs_root.py tests/test_pack_modularity.py tests/test_rules_loader*.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(team-4.2): chọn thư mục gói luật lúc chạy (W05)`

---

### Task 2: SnapshotManager — stage / publish / restore / pin

**Files:**
- Modify: `src/rag/legal/snapshots.py` (thêm bảng `pins` vào `_INDEX_SCHEMA`; tách thân `_write_locked`)
- Test: `tests/test_snapshots_stage.py`

**Interfaces:**
- Produces:
  - `SnapshotManager.stage(reason: str, actor: str, fn: Callable[[LegalService], T], *, progress=None) -> WriteResult[T]`
    — như `write` nhưng dừng ở `validated`, không đổi `CURRENT`.
  - `SnapshotManager.publish(snapshot_id: str) -> Snapshot` — yêu cầu status `validated` và `parent_id == current().snapshot_id`,
    sai ⇒ `StaleStagingError(RuntimeError)`; đúng ⇒ `published` + đổi `CURRENT`. Giữ khoá ghi.
  - `SnapshotManager.discard(snapshot_id: str) -> None` — bỏ staging `validated` (status `failed`, lỗi "bị chặn").
  - `SnapshotManager.restore(target_id: str, reason: str, actor: str) -> Snapshot` — snapshot mới (parent = current) chép
    kho của `target_id`, validate, công bố.
  - `SnapshotManager.pin(snapshot_id: str, by: str) -> None`, `pinned() -> set[str]`; `cleanup` bỏ qua snapshot ghim.
  - `write` giữ hành vi cũ (= stage + publish trong cùng khoá).

- [ ] **Step 1: Viết test hỏng** (dùng `tests/legal_corpus.py` dựng kho nhỏ như các test snapshot hiện có)

```python
def test_stage_does_not_move_current(mgr):
    before = mgr.current().snapshot_id
    res = mgr.stage("w05:test", "tung", lambda svc: None)
    assert res.snapshot.status == "validated" and mgr.current().snapshot_id == before
    assert mgr.publish(res.snapshot.snapshot_id).status == "published"
    assert mgr.current().snapshot_id == res.snapshot.snapshot_id

def test_publish_rejects_stale_parent(mgr):
    a = mgr.stage("a", "tung", lambda svc: None).snapshot
    mgr.write("other", "khanh", lambda svc: None)
    with pytest.raises(StaleStagingError):
        mgr.publish(a.snapshot_id)

def test_restore_creates_newer_copy(mgr):
    first = mgr.current()
    mgr.write("change", "tung", add_one_document)
    restored = mgr.restore(first.snapshot_id, "rollback:test", "tung")
    assert restored.seq > first.seq and restored.parent_id != first.snapshot_id
    assert {d.document_key for d in mgr.store().documents()} == {d.document_key for d in mgr.store(first.snapshot_id).documents()}

def test_cleanup_keeps_pinned(mgr):
    first = mgr.current().snapshot_id
    mgr.pin(first, "release:r1")
    for i in range(5):
        mgr.write(f"w{i}", "tung", lambda svc: None)
    mgr.cleanup(keep=1)
    assert mgr.store(first) is not None
```

- [ ] **Step 2: Chạy, xác nhận FAIL** — `pytest tests/test_snapshots_stage.py -q`.
- [ ] **Step 3: Cài đặt** theo Interfaces; tách phần "chép + fn + build_all + validate" của `_write_locked` thành
  `_build_locked(...) -> (sid, value)` dùng chung cho `write`/`stage`/`restore` (`restore` chép `target.catalog_path` thay vì
  `parent.catalog_path` và `fn` rỗng).
- [ ] **Step 4: Chạy** test mới + `pytest tests/test_*snapshot*.py tests/test_legal_runtime*.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(team-4.2): snapshot luật stage/publish/restore/pin (W05)`

---

### Task 3: WorkflowStore — mục duyệt, trạng thái, audit

**Files:**
- Create: `src/rag/watch/__init__.py`, `src/rag/watch/store.py`
- Test: `tests/test_watch_store.py`

**Interfaces:**
- Produces:
  - `ItemKind = Literal["law_change", "source_error", "pack_change", "impact", "amendment"]`
  - `TRANSITIONS: dict[ItemKind, dict[str, set[str]]]` — trạng thái hợp lệ:
    - `law_change`: `detected → {approved, rejected}`, `approved → {published, blocked}`, `blocked → {detected}` (sửa lại),
      `detected → detected` (sửa)
    - `source_error`: `open → {dismissed}`
    - `pack_change`: `proposed → {proposed, approved, rejected}`, `approved → {published, blocked, proposed}`, `blocked → {proposed}`
    - `impact`: `open → {action_needed, info, missing_facts}`, `missing_facts → {action_needed, info, missing_facts}`,
      mọi trạng thái → `stale` (khi bản phát hành mới thay)
    - `amendment`: `brief → {brief, outline, rejected}`, `outline → {brief, outline, draft, rejected}`,
      `draft → {brief, outline, draft, checked, rejected}`, `checked → {brief, outline, draft, approved, rejected}`,
      `approved → {brief, outline, draft, published}`
  - `@dataclass(frozen=True) Item(item_id: str, kind: ItemKind, state: str, title: str, dedupe_key: str | None,
    release_id: str | None, contract_id: str | None, payload: dict, content_version: int, created_at: datetime,
    updated_at: datetime)`
  - `@dataclass(frozen=True) AuditRow(item_id, actor, action, from_state, to_state, diff: dict | None, content_version: int,
    reason: str | None, at: datetime)`
  - `WorkflowStore(path: Path, *, now: Callable[[], datetime] = utcnow)` với:
    `create(kind, state, title, payload, *, actor, dedupe_key=None, release_id=None, contract_id=None) -> Item | None`
    (None khi `dedupe_key` đã tồn tại ở bất kỳ trạng thái nào);
    `get(item_id) -> Item`; `list(kind=None, states=None) -> list[Item]`;
    `transition(item_id, to_state, *, actor, action, reason=None, payload=None, expected_version=None) -> Item`
    (sai bảng ⇒ `InvalidTransition(ValueError)`; `action == "reject"` không lý do ⇒ `ValueError`; `payload` khác ⇒ tăng
    `content_version` và ghi `diff` = `{"before": cũ, "after": mới}` chỉ các khóa đổi; `expected_version` lệch ⇒
    `StaleItemError(ValueError)`);
    `audit(item_id=None) -> list[AuditRow]`;
    `add_alert(release_id, contract_id, rule_key, level: Literal["action","missing_facts"], message, item_id) -> bool`
    (False khi trùng khóa); `alerts(open_only=True) -> list[dict]`; `close_alert(alert_id, actor) -> None`;
    `record_metric(name: str, value: float, labels: dict | None = None) -> None`; `metrics(name=None, since=None) -> list[dict]`;
    `start_run(mode: str) -> str`, `finish_run(run_id, *, checked: int, new: int, errors: int, error: str | None = None) -> None`,
    `runs(limit=20) -> list[dict]`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_transition_writes_audit_atomically(store):
    it = store.create("law_change", "detected", "NĐ X", {"keys": ["nghi-dinh:1/2026/NĐ-CP"]}, actor="system", dedupe_key="k1")
    store.transition(it.item_id, "approved", actor="tung", action="approve")
    rows = store.audit(it.item_id)
    assert [(r.action, r.from_state, r.to_state) for r in rows] == [("create", None, "detected"), ("approve", "detected", "approved")]

def test_reject_requires_reason(store): ...  # ValueError khi reason rỗng
def test_invalid_transition(store): ...      # detected -> published => InvalidTransition
def test_dedupe_returns_none(store): ...     # create cùng dedupe_key lần 2 => None, kể cả khi lần 1 đã rejected
def test_edit_bumps_version_and_records_diff(store):
    it = store.create("pack_change", "proposed", "p", {"values": {"I": 1}}, actor="system")
    it2 = store.transition(it.item_id, "proposed", actor="tung", action="edit", payload={"values": {"I": 2}})
    assert it2.content_version == 2
    assert store.audit(it.item_id)[-1].diff == {"values": {"before": {"I": 1}, "after": {"I": 2}}}
def test_stale_version_rejected(store): ...  # expected_version=1 sau khi đã lên 2 => StaleItemError
def test_alert_dedupe(store): ...            # add_alert lần 2 cùng (release, contract, rule) => False
```

- [ ] **Step 2: FAIL** — `pytest tests/test_watch_store.py -q`.
- [ ] **Step 3: Cài đặt** SQLite một file, `PRAGMA journal_mode=WAL`, mỗi phương thức ghi trong một `with conn:`; payload
  JSON (`ensure_ascii=False`). Bảng: `items`, `audit`, `watch_runs`, `releases` (Task 4 dùng), `alerts`
  (UNIQUE(release_id, contract_id, rule_key)), `metrics`.
- [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): kho trạng thái + audit W05`

---

### Task 4: ReleaseManager — bản phát hành, bộ gói, rollback

**Files:**
- Create: `src/rag/watch/releases.py`
- Test: `tests/test_watch_releases.py`

**Interfaces:**
- Consumes: Task 1 `use_packs_root`; Task 2 `stage/publish/restore/pin`; Task 3 `WorkflowStore`.
- Produces:
  - `@dataclass(frozen=True) Release(release_id: str, legal_snapshot_id: str, pack_set_id: str, packs: dict[str, str],
    gate_report: dict | None, reason: str, actor: str, created_at: datetime, parent_release_id: str | None)`
    (`packs` = `{pack_id: version}` đọc từ `pack.yaml` của bộ gói).
  - `ReleaseManager(w05_dir: Path, snapshots: SnapshotManager, store: WorkflowStore, *, default_packs: Path = PACKS_ROOT)`
    - `current() -> Release` — khởi tạo lần đầu: bộ gói `set-0000` chép từ `default_packs`, release `r-0001` trỏ snapshot
      hiện hành, ghim snapshot.
    - `pack_dir(pack_set_id: str) -> Path` (= `w05_dir/"packs"/pack_set_id`).
    - `new_pack_set(base_set_id: str, edit: Callable[[Path], None]) -> str` — chép bộ gói sang id mới, gọi `edit(dir)`,
      nạp thử mọi gói (`load_packs` với `root`), lỗi ⇒ xóa thư mục, ném `CatalogError`.
    - `create(*, legal_snapshot_id: str, pack_set_id: str, gate_report: dict | None, reason: str, actor: str) -> Release`
      — ghi release, ghi con trỏ `w05_dir/"RELEASE"` (atomic như `CURRENT`), ghim snapshot, `use_packs_root(pack_dir)`.
    - `list() -> list[Release]`, `get(release_id) -> Release`.
    - `rollback(to_release_id: str, *, actor: str, reason: str) -> Release` — `snapshots.restore(target.legal_snapshot_id, f"rollback:{to}", actor)`
      ⇒ `create(legal_snapshot_id=<mới>, pack_set_id=target.pack_set_id, gate_report=None, reason=f"rollback:{to}:{reason}", actor)`.
      Không kiểm truy xuất ở đây (Task 5 làm).
    - `activate() -> None` — đặt `use_packs_root` theo release hiện hành (gọi khi khởi động server/CLI).

- [ ] **Step 1: Viết test hỏng**

```python
def test_bootstrap_release(rm, mgr):
    r = rm.current()
    assert r.legal_snapshot_id == mgr.current().snapshot_id and r.pack_set_id == "set-0000"
    assert r.legal_snapshot_id in mgr.pinned() and r.packs["labor"] == "0.1"

def test_new_pack_set_validates(rm):
    with pytest.raises(CatalogError):
        rm.new_pack_set("set-0000", lambda d: (d / "labor" / "concepts.yaml").write_text("rác: [", encoding="utf-8"))
    assert not (rm.pack_dir("set-0001")).exists()

def test_rollback_restores_snapshot_content_and_packs(rm, mgr):
    r1 = rm.current()
    sid = mgr.write("add", "tung", add_one_document).snapshot.snapshot_id
    ps = rm.new_pack_set(r1.pack_set_id, bump_labor_version)
    rm.create(legal_snapshot_id=sid, pack_set_id=ps, gate_report={}, reason="t", actor="tung")
    r3 = rm.rollback(r1.release_id, actor="tung", reason="sai số")
    assert r3.pack_set_id == r1.pack_set_id and r3.legal_snapshot_id == mgr.current().snapshot_id
    assert r3.legal_snapshot_id != r1.legal_snapshot_id
    assert docs(mgr, r3.legal_snapshot_id) == docs(mgr, r1.legal_snapshot_id)
    assert packs_root() == rm.pack_dir(r1.pack_set_id)
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): bản phát hành W05 (snapshot luật + bộ gói), rollback`

---

### Task 5: Cổng regression + bộ truy xuất cố định

**Files:**
- Create: `src/rag/watch/gates.py`, `data/team-4.2/w05/gates.yaml`, `data/team-4.2/w05/probes.yaml`
- Test: `tests/test_watch_gates.py`

**Interfaces:**
- Consumes: Task 1 `packs_root_override`; `rag.rules.bench.cases.load_cases`, `rag.rules.bench.evalrun.run_case`;
  `rag.temporal.index.VersionedIndex`.
- Produces:
  - `@dataclass(frozen=True) GateConfig(version: str, rule_engine: str, probe_k: int, agent_max_drop: int)` —
    `load_gates(path: Path) -> GateConfig`. `gates.yaml` ban đầu:
    ```yaml
    version: "2026-11-30"
    rule_engine: network
    probe_k: 5
    agent_max_drop: 2      # cổng tay: bench test 50 so với run6, tụt tối đa 2 câu
    ```
  - `@dataclass(frozen=True) Probe(probe_id: str, query: str, day: date, expect_article: str, about: tuple[str, ...])`
    (`expect_article` = `article_id` của `VersionedChunk`; `about` = document_key mà câu hỏi phụ thuộc) — `load_probes(path) -> list[Probe]`.
  - `rule_gate(base_root: Path, cand_root: Path, expected_rules: set[str], engine: str) -> dict` —
    `{"passed": bool, "changed": [{"case","rule","before","after"}], "unexpected": [...]}`; `expected_rules` là
    `"<concept_id>/<rule_id>"`; đổi ngoài tập ⇒ `unexpected`, `passed=False`.
  - `run_probes(store: LegalStore, probes: list[Probe], k: int) -> dict[str, dict]` — `{probe_id: {"hit": bool, "rank": int|None, "top": [article_id...]}}`
    (BM25: `VersionedIndex(store).build()` rồi `search(query, day, day, k)`).
  - `probe_gate(base: dict, cand: dict, probes: list[Probe], changed_docs: set[str]) -> dict` — probe có `about ∩ changed_docs = ∅`
    phải có `hit` bằng base; probe liên quan phải `hit=True`; `{"passed", "regressed": [...], "related_missed": [...]}`.
  - `write_report(dir: Path, release_tag: str, report: dict) -> Path` — ghi `report.json` + `REPORT.md` (tiếng Việt).
- `probes.yaml`: ~20 câu viết tay từ kho thật (`python -m rag.legal show ...` để lấy `article_id`), trong đó ≥3 câu về
  lương tối thiểu vùng (`about: [nghi-dinh:293/2025/NĐ-CP]`, ngày 2026-03-01) và ≥10 câu BLLĐ không liên quan.

- [ ] **Step 1: Viết test hỏng**

```python
def test_rule_gate_flags_unexpected_change(tmp_path):
    base, cand = copy_packs(tmp_path, "base"), copy_packs(tmp_path, "cand")
    set_min_wage_value(cand, region="I", period="2026-01-01", value=9_000_000)
    rep = rule_gate(base, cand, expected_rules=set(), engine="network")
    assert not rep["passed"] and any(x["rule"].startswith("wage.min_wage/") for x in rep["unexpected"])
    assert rule_gate(base, cand, expected_rules={"wage.min_wage/r1"}, engine="network")["passed"]

def test_probe_gate_regression_and_related():
    probes = [Probe("p1", "q", date(2026, 3, 1), "A", ("x",)), Probe("p2", "q", date(2026, 3, 1), "B", ("y",))]
    base = {"p1": {"hit": True}, "p2": {"hit": False}}
    cand = {"p1": {"hit": False}, "p2": {"hit": True}}
    rep = probe_gate(base, cand, probes, changed_docs={"y"})
    assert not rep["passed"] and rep["regressed"] == ["p1"] and rep["related_missed"] == []
```
Ghi chú: nếu bộ golden hiện có không phủ `wage.min_wage` với ngày ≥ 2026-01-01, test tạo một case phẳng tạm trong
`tmp_path` theo định dạng `tests/fixtures/rete/README.md` và truyền `cases_root` (thêm tham số `cases_root: Path = FIXTURES` vào `rule_gate`).

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt + viết `probes.yaml` từ kho thật; chạy `run_probes` trên snapshot hiện
  hành, mọi probe phải `hit` (sửa câu tới khi đạt — đây là đường nền).** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): cổng regression W05 (rule + truy xuất cố định)`

---

### Task 6: Danh sách theo dõi + phát hiện (vbpl / phát lại)

**Files:**
- Create: `src/rag/watch/detect.py`
- Test: `tests/test_watch_detect.py`

**Interfaces:**
- Consumes: `rag.legal.discovery.discover`, `Seed`; `SnapshotManager.scratch()`; Task 3 store; `load_packs`.
- Produces:
  - `watch_keys(root: Path | None = None) -> set[str]` — mọi `document_key` trong `anchors[].pid` (phần trước `#`),
    `value_sources[].document_key`, `rules[].law.*.periods[].source` của mọi gói dưới `root`.
  - `@dataclass(frozen=True) Found(document: LegalDocument, relations: tuple[DocumentRelation, ...])`
  - `class Source(Protocol): def find(self, store: LegalStore, keys: set[str]) -> tuple[list[Found], list[tuple[str, str]]]`
    (trả `(found, errors)`; `errors` = `(nhãn, lý do)`).
  - `VbplSource(client, raw_dir: Path, max_depth: int = 1)` — chạy `discover` trên **bản sao** kho (`scratch`), seeds =
    `Seed(doc.doc_type, doc.doc_number)` của các key đang có; `Found` = văn bản trong `report.added` chưa có trong kho thật,
    kèm quan hệ của nó; `report.rejected` lý do `discovery.no_content` ⇒ `errors`.
  - `ReplaySource(path: Path)` — đọc `replay.json` `{documents: [{legal_document: {...}, relations: [...]}]}` (định dạng
    `rag.legal.store.encode`); trả các văn bản chưa có trong kho.
  - `classify_found(found: Found, store: LegalStore, service_factory) -> tuple[Literal["law_change","source_error"], dict]`
    — `source_error` khi: file text không có/checksum sai, text rỗng, `parse_structure` ra 0 Điều; văn bản cùng key đã có
    mà checksum khác ⇒ `law_change` với `payload["text_changed"] = diff_articles(...)` dạng dict.
  - `run_detection(store: WorkflowStore, snapshots: SnapshotManager, source: Source, *, mode: str, root: Path | None = None) -> dict`
    — `start_run` → `find` → mỗi `Found` tạo mục (dedupe_key = `f"{document_key}:{raw_checksum}"`; `source_error` dedupe
    tương tự); payload `law_change`: `{"document": encode(doc), "relations": [...], "watched_targets": [...], "op_preview": [...]}`
    (`op_preview` = `plan_operations` chạy trên `scratch` sau khi thêm văn bản: loại thao tác, đích, `review_status`, lý do);
    `finish_run` với số đếm; trả `{"run_id", "new_items", "errors"}`. Ghi metric `watch.latency_s`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_watch_keys_include_value_sources():
    keys = watch_keys()
    assert "nghi-dinh:293/2025/NĐ-CP" in keys and "bo-luat:45/2019/QH14" in keys

def test_replay_creates_one_law_change(ws, mgr, replay_file):
    out = run_detection(ws, mgr, ReplaySource(replay_file), mode="replay")
    items = ws.list(kind="law_change")
    assert len(out["new_items"]) == 1 and items[0].state == "detected"
    assert items[0].payload["document"]["document_key"] == "nghi-dinh:293/2025/NĐ-CP"

def test_rejected_change_not_recreated(ws, mgr, replay_file):
    run_detection(ws, mgr, ReplaySource(replay_file), mode="replay")
    it = ws.list(kind="law_change")[0]
    ws.transition(it.item_id, "rejected", actor="tung", action="reject", reason="không liên quan")
    out = run_detection(ws, mgr, ReplaySource(replay_file), mode="replay")
    assert out["new_items"] == [] and len(ws.list(kind="law_change")) == 1

def test_empty_text_is_source_error(ws, mgr, replay_with_empty_text):
    run_detection(ws, mgr, ReplaySource(replay_with_empty_text), mode="replay")
    assert ws.list(kind="source_error") and not ws.list(kind="law_change")

def test_run_recorded(ws, mgr, replay_file):
    run_detection(ws, mgr, ReplaySource(replay_file), mode="replay")
    assert ws.runs()[0]["new"] == 1 and ws.runs()[0]["mode"] == "replay"
```
Fixture `replay_file`: kho nhỏ từ `tests/legal_corpus.py` + một văn bản thêm (text Điều 1..2) ở định dạng replay.

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): theo dõi nguồn vbpl, phát lại, phân loại lỗi nguồn (W05)`

---

### Task 7: Duyệt văn bản luật → staging → cổng → công bố

**Files:**
- Create: `src/rag/watch/law_flow.py`
- Test: `tests/test_watch_law_flow.py`

**Interfaces:**
- Consumes: Task 2, 3, 4, 5, 6.
- Produces:
  - `edit_law_change(ws, item_id, *, actor, edits: dict, expected_version: int) -> Item` — `edits` nhận
    `{"effective_from": "YYYY-MM-DD"}` và `{"op_decisions": {operation_id: "approve"|"reject"}}`; chỉ ở `detected`/`blocked`
    (từ `blocked` về `detected`).
  - `reject_law_change(ws, item_id, *, actor, reason) -> Item`.
  - `approve_law_change(ctx: W05Context, item_id, *, actor, note: str) -> Item` — thao tác `pending` hoặc có lý do xung
    đột trong `op_preview` mà chưa có trong `op_decisions` ⇒ `ValueError("Còn N thao tác chưa quyết định …")`, mục giữ
    nguyên; đủ quyết định ⇒ `detected → approved`; `snapshots.stage`
    với fn: `upsert_document`, `add_relation` từng quan hệ, áp `effective_from` sửa tay (ghi `vbpl_effective_from`), rồi
    với mỗi `op_decisions` gọi `svc.plan_operations(key)` và `svc.decide(ReviewDecision(f"op:{op_id}", action, actor, note, {}, now))`;
    staging xong ⇒ cổng: `run_probes` base (snapshot hiện hành) và cand (staging), `probe_gate(..., changed_docs={key} ∪ đích quan hệ)`,
    `rule_gate(current_pack_dir, current_pack_dir, set(), engine)` (gói không đổi ⇒ phải không đổi gì) ⇒ ghi báo cáo
    `w05_dir/"regression"/<item_id>-<n>/`. Đạt ⇒ `publish` ⇒ `rm.create(...)` ⇒ mục `published` (payload thêm `release_id`)
    ⇒ gọi `ctx.on_published(release)`; trượt ⇒ `snapshots.discard`, mục `blocked` với `reason` = tóm tắt báo cáo;
    `StaleStagingError` ⇒ `discard`, `blocked`, lý do "Kho luật vừa đổi trong lúc dựng — hãy duyệt lại".
  - `@dataclass W05Context(ws: WorkflowStore, snapshots: SnapshotManager, releases: ReleaseManager, w05_dir: Path,
    gates: GateConfig, probes: list[Probe], llm_factory: Callable[[], Any], contracts: Callable[[], ContractStore],
    on_published: Callable[[Release], None] = lambda r: None)` — đặt trong `rag/watch/__init__.py` và dùng lại ở mọi task sau.
    `open_context(data_dir: Path) -> W05Context` dựng mặc định từ `Settings`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_approve_publishes_and_creates_release(ctx, detected_item):
    it = approve_law_change(ctx, detected_item, actor="tung", note="ok")
    assert it.state == "published" and ctx.releases.current().release_id == it.payload["release_id"]
    assert ctx.snapshots.store().document("nghi-dinh:9/2026/NĐ-CP") is not None

def test_probe_regression_blocks(ctx, detected_item, monkeypatch):
    monkeypatch.setattr(law_flow, "run_probes", fake_probes(base_hit=True, cand_hit=False))
    before = ctx.snapshots.current().snapshot_id
    it = approve_law_change(ctx, detected_item, actor="tung", note="ok")
    assert it.state == "blocked" and ctx.snapshots.current().snapshot_id == before
    assert (ctx.w05_dir / "regression").exists()

def test_law_approval_stale_parent(ctx, detected_item, monkeypatch):
    # chen một lần ghi khác giữa stage và publish
    ...
    assert it.state == "blocked" and "vừa đổi" in ctx.ws.audit(it.item_id)[-1].reason

def test_edit_from_blocked_returns_to_detected(ctx, blocked_item): ...
def test_undecided_conflict_refuses_approval(ctx, conflicted_item):
    with pytest.raises(ValueError, match="chưa quyết định"):
        approve_law_change(ctx, conflicted_item, actor="tung", note="ok")
    assert ctx.ws.get(conflicted_item).state == "detected"
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): duyệt văn bản luật qua staging + cổng regression (W05)`

---

### Task 8: Tính ảnh hưởng

**Files:**
- Create: `src/rag/watch/impact.py`
- Modify: `ui/contracts_api.py:535` (ghi `release_id` vào `concept_check`), `ui/contracts_api.py:556-563` (`stale` thêm
  lý do bản phát hành), `ui/contracts_api.py:135-136`
- Test: `tests/test_watch_impact.py`, thêm 1 test vào `tests/test_contracts_api.py`

**Interfaces:**
- Consumes: `parse_provision_id`; `load_packs`; `contract_facts`; Task 3, 4, 7.
- Produces:
  - `@dataclass(frozen=True) Change(document_key: str, pid: str | None, kind: str, effective_from: date | None, source_key: str)`
    — `pid=None` nghĩa là cả văn bản.
  - `changes_between(old: LegalStore, new: LegalStore) -> list[Change]` — thao tác có trong `new` mà không có trong `old`
    (theo `operation_id`), `review_status ∈ {auto_accepted, approved}`: đích ⇒ `pid` qua `provision_id(target_document_key, target, kind)`
    (`REPEAL_DOCUMENT` ⇒ `pid=None`); cộng quan hệ mới `THAY_THE`/`BAI_BO` ⇒ `Change(target, None, relation, doc mới.vbpl_effective_from, source)`.
  - `pid_related(a: str, b: str) -> bool` — cùng `document_key` và một địa chỉ là tiền tố của địa chỉ kia theo
    `(article, clause, point)` của `parse_provision_id`; `None`-pid (cả văn bản) liên quan mọi pid cùng key.
  - `@dataclass(frozen=True) Touch(concept_id: str, rule_id: str, via: Literal["anchor","value_source"], change: Change, law_value: str | None)`
  - `touched_rules(changes: list[Change], catalog: Catalog) -> list[Touch]` — `anchor`: `pid_related(change, anchor.pid)`;
    `value_source`: `change.document_key` ∈ `value_sources[].document_key` ∪ `periods[].source` của rule (khi khớp qua
    `periods`, `law_value` = tên giá trị luật).
  - `active_on(contract: Contract, day: date, catalog: Catalog) -> bool | None` — từ `contract_facts(c.facts, sign_date=c.sign_date, ctx=catalog.context)`:
    `contract_kind == "khong_xac_dinh_thoi_han"` ⇒ True; có `term_months` và `sign_date` ⇒ `sign_date + term` > `day`
    (cộng tháng bằng `dateutil.relativedelta` nếu có sẵn trong deps, không thì tự cộng tháng); thiếu ⇒ None.
  - `compute_impact(ctx: W05Context, old_release: Release, new_release: Release) -> dict` — với mọi hợp đồng `persist`
    trong `ContractStore` (gói theo `facts.document_kind`): chưa soát ⇒ vào `"unchecked"`; có kết quả trên rule bị chạm và
    `active_on(...) is not False` ⇒ tạo mục `impact` state `open`, `release_id=new`, `contract_id`, dedupe
    `f"{new.release_id}:{cid}"`, payload `{"touches": [...], "check_day": <ngày hiệu lực sớm nhất ≥ ngày ký>, "term_unknown": bool}`.
    Trả `{"items": [...], "unchecked": [...], "expired": [...], "touches": [...]}`.
  - `contracts_api.concept_check` lưu thêm `"release_id": <release hiện hành hoặc None>`; `last_concept_check` trả
    `stale_reasons: list[str]` (`"facts"`, `"release"`), `stale = bool(stale_reasons)`; thiếu `release_id` ⇒ coi là release đầu tiên.

- [ ] **Step 1: Viết test hỏng**

```python
def test_pid_related_levels():
    k = "bo-luat:45/2019/QH14"
    assert pid_related(f"{k}#d90", f"{k}#d90.k2") and pid_related(f"{k}#d90.k2.a", f"{k}#d90")
    assert not pid_related(f"{k}#d90.k1", f"{k}#d90.k2") and not pid_related(f"{k}#d9", f"{k}#d90")

def test_repeal_document_touches_value_source():
    ch = Change("nghi-dinh:74/2024/NĐ-CP", None, "THAY_THE", date(2026, 1, 1), "nghi-dinh:293/2025/NĐ-CP")
    t = touched_rules([ch], load_packs(["labor"]))
    assert any(x.concept_id == "wage.min_wage" and x.via == "value_source" for x in t)

def test_active_on():
    assert active_on(contract(sign=date(2024, 1, 1), term="12 tháng"), date(2026, 1, 1), cat) is False
    assert active_on(contract(sign=date(2025, 6, 1), term="36 tháng"), date(2026, 1, 1), cat) is True
    assert active_on(contract(sign=date(2025, 6, 1), kind="không xác định thời hạn"), date(2026, 1, 1), cat) is True
    assert active_on(contract(sign=date(2025, 6, 1)), date(2026, 1, 1), cat) is None

def test_unchecked_and_legacy_contracts(ctx, contracts_fixture): ...  # chưa soát -> unchecked; thiếu release_id -> vẫn tính
def test_expired_contract_skipped(ctx, contracts_fixture): ...
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS** + `pytest tests/test_contracts_api.py -q`.
- [ ] **Step 5: Commit** `feat(team-4.2): tính hợp đồng bị ảnh hưởng khi luật đổi (W05)`

---

### Task 9: Đề xuất sửa gói luật (LLM) + tự kiểm + duyệt

**Files:**
- Create: `src/rag/watch/pack_change.py`, `src/rag/watch/llm.py`
- Test: `tests/test_watch_pack_change.py`

**Interfaces:**
- Consumes: Task 3, 4, 5, 8 (`Touch` có `via="value_source"`); `ask_json`, `quote_ok`, `new_mask_state`; `quantity.grounded`.
- Produces:
  - `rag.watch.llm.metered(llm, ws: WorkflowStore, step: str)` — bọc `llm.complete`: ghi metric `llm.latency_s`,
    `llm.calls`, `llm.errors` (nhãn `step`, và `kind` = `"timeout"|"token_limit"|"tool"` theo loại ngoại lệ), `llm.tokens`
    nếu client trả usage.
  - `PROMPT_VERSION = "w05-pack-period-1"`; `propose_period(llm, *, pack_id: str, concept_id: str, rule_id: str, law_value: str,
    current: dict, new_doc_key: str, new_text: str, effective_from: date | None) -> dict` — trả
    `{"valid_from": "YYYY-MM-DD", "source": new_doc_key, "values": {key: number}, "quotes": {key: "câu trích"}}`.
    Payload gửi LLM: tên giá trị, đơn vị, `by` và miền khóa (khóa của kỳ gần nhất), kỳ gần nhất, text văn bản mới (cắt
    ≤ 30 000 ký tự, ưu tiên các Điều có chứa ít nhất một khóa miền hoặc đơn vị).
  - `self_check(proposal: dict, *, current: dict, new_text: str, effective_from: date | None, pack_dir: Path, pack_id: str) -> list[str]`
    — lỗi tiếng Việt: câu trích không có trong text (`quote_ok`); số không có trong câu trích (`grounded(value, quote)`);
    thiếu/thừa khóa so với kỳ gần nhất; `valid_from` ≠ `effective_from` (khi biết); YAML sau khi ghép không nạp được.
  - `apply_period(pack_dir: Path, pack_id: str, concept_id: str, rule_id: str, law_value: str, period: dict) -> None` —
    ghép kỳ vào `concepts.yaml` bằng `ruamel.yaml` (round-trip, giữ chú thích và kiểu flow `{...}` để chép ngược về repo
    còn đọc được; thêm `ruamel.yaml` vào `pyproject.toml` bằng `uv add ruamel.yaml` trong task này), giữ thứ tự
    `valid_from` tăng dần; tăng `version` trong `pack.yaml` lên một bậc phụ (`0.1` → `0.2`).
  - `create_pack_changes(ctx, touches: list[Touch], release: Release) -> list[Item]` — mỗi `(concept_id, rule_id, law_value, source doc)`
    một mục `pack_change` `proposed`, payload `{"proposal", "errors", "concept_id", "rule_id", "law_value", "pack_id", "doc_key", "prompt_version"}`.
  - `edit_pack_change(ws, item_id, *, actor, proposal: dict, expected_version) -> Item` (chạy lại `self_check`; từ `approved`/`blocked` về `proposed`).
  - `approve_pack_change(ctx, item_id, *, actor, note) -> Item` — `errors` không rỗng ⇒ `ValueError`; `new_pack_set(current.pack_set_id, apply_period...)`
    ⇒ `rule_gate(current_dir, new_dir, {f"{concept_id}/{rule_id}"}, engine)` ⇒ đạt: `releases.create(legal_snapshot_id=current.legal_snapshot_id, pack_set_id=new, ...)`,
    mục `published`, `on_published`; trượt: mục `blocked`, xóa bộ gói mới.
  - `reject_pack_change(ws, item_id, *, actor, reason) -> Item`.

- [ ] **Step 1: Viết test hỏng** (LLM giả trả JSON ghi sẵn; text = Điều 3 NĐ 293/2025 rút từ kho thật thành fixture
  `tests/fixtures/w05/nd293_dieu3.txt`)

```python
GOLD = {"I": 5310000, "II": 4730000, "III": 4140000, "IV": 3700000}

def test_self_check_accepts_gold(pack_dir_without_293):
    errs = self_check(proposal(GOLD, valid_from="2026-01-01"), current=period_74(), new_text=ND293,
                      effective_from=date(2026, 1, 1), pack_dir=pack_dir_without_293, pack_id="labor")
    assert errs == []

def test_self_check_catches_ungrounded_number(pack_dir_without_293):
    bad = proposal({**GOLD, "I": 5400000}, valid_from="2026-01-01")
    assert any("Vùng I" in e or "I" in e for e in self_check(bad, current=period_74(), new_text=ND293,
               effective_from=date(2026, 1, 1), pack_dir=pack_dir_without_293, pack_id="labor"))

def test_self_check_missing_region(...): ...           # thiếu "IV" => lỗi
def test_apply_period_sorted_and_version_bumped(tmp_path): ...
def test_approve_creates_release_with_new_pack_set(ctx_demo, pack_item): ...
def test_approve_blocked_when_errors(ctx_demo, pack_item_with_errors): ...   # ValueError, state giữ proposed
def test_edit_after_approve_returns_to_proposed(...): ...
def test_metered_records_error_kind(ws): ...           # TimeoutError -> kind "timeout"
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): đề xuất sửa gói luật có trích dẫn, tự kiểm, duyệt (W05)`

---

### Task 10: Soát lại hợp đồng ứng viên + cảnh báo

**Files:**
- Create: `src/rag/watch/recheck.py`
- Test: `tests/test_watch_recheck.py`

**Interfaces:**
- Consumes: `check_contract(None, deepcopy(c), at=..., rules_only=True, day=..., user_facts=..., document_kind=...)`,
  `report_json`, `compare_results`; Task 3, 8.
- Produces:
  - `recheck_impact(ctx, item_id: str) -> Item` — đọc mục `impact` (`open`/`missing_facts`); chạy rule trên hợp đồng tại
    `payload.check_day` với gói hiện hành (sau khi gói đã duyệt) và `user_facts` đã lưu + `payload.user_facts`; so với
    kết quả đã lưu (`concept_check.result.report.results`) bằng `compare_results`; chỉ xét kết quả của rule bị chạm.
    Phân loại: có rule bị chạm `after.status == "FAIL"` mà trước không `FAIL` ⇒ `action_needed`, `add_alert(level="action")`,
    tạo mục `amendment` (Task 11 `create_brief`); có rule bị chạm `UNKNOWN` với `missing_facts` ⇒ `missing_facts`,
    `add_alert(level="missing_facts")`, payload `questions` (từ `report.questions`); còn lại ⇒ `info`, không cảnh báo.
    Payload thêm `{"diff": ..., "before_release": ..., "after_release": ...}`.
  - `answer_missing(ctx, item_id, *, actor, answers: dict) -> Item` — gộp vào `payload.user_facts`, gọi lại `recheck_impact`.
  - `recheck_all(ctx, release_id: str) -> dict` — mọi `impact` `open` của release; trả đếm theo trạng thái.
  - `mark_stale(ws, release_id: str) -> int` — mục `impact` của release khác `release_id` và chưa xử lý ⇒ `stale`.

- [ ] **Step 1: Viết test hỏng** (hợp đồng demo từ Task 15 fixture: lương 5 000 000, vùng I, ký 2025-06-01, 36 tháng)

```python
def test_pass_to_fail_creates_alert_and_brief(ctx_demo_after_pack):
    it = recheck_impact(ctx_demo_after_pack, impact_id)
    assert it.state == "action_needed"
    assert ctx.ws.alerts()[0]["rule_key"] == "wage.min_wage/r1"
    assert [a.kind for a in ctx.ws.list(kind="amendment")] == ["amendment"]

def test_unchanged_is_info_no_alert(...): ...         # lương 6 000 000 -> info, alerts rỗng
def test_missing_region_asks_question(...): ...       # không có wage_region -> missing_facts, questions có wage_region
def test_answer_missing_reruns(...): ...              # trả lời "I" -> action_needed
def test_second_recheck_no_duplicate_alert(...): ...
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): soát lại hợp đồng bị ảnh hưởng, cảnh báo có thể hành động (W05)`

---

### Task 11: Nháp phụ lục — brief → outline → nháp → kiểm tra → duyệt → xuất bản

**Files:**
- Create: `src/rag/watch/appendix.py`
- Test: `tests/test_watch_appendix.py`

**Interfaces:**
- Consumes: `copy_for_version`, `append_appendix`, `extract_part_facts`, `reopen_changed_fields`, `check_contract`,
  `PageText`; `ask_json`, `quote_ok`; Task 3, 9 (`metered`), 10.
- Produces:
  - `create_brief(ctx, impact: Item) -> Item` — mục `amendment` state `brief`, `contract_id`, payload
    `{"brief": {"contract_id", "points": [{"rule_key", "label", "contract_value", "law_value", "law_pid", "contract_quote", "law_quote"}], "check_day"},
      "outline": None, "draft": None, "check": None, "impact_id"}`. Bằng chứng: `contract_quote` từ `facts_used[*].quote`/`evidence`
    của kết quả, `law_quote` từ `AnchorLawBasis` hoặc text văn bản nguồn (đoạn chứa giá trị).
  - `edit_brief(ws, item_id, *, actor, brief: dict, expected_version) -> Item` — về `brief`, xóa `outline`, `draft`, `check`.
  - `OUTLINE_PROMPT = "w05-appendix-outline-1"`; `propose_outline(ctx, item_id, *, actor) -> Item` — LLM trả
    `{"items": [{"clause_ref": "Điều 5", "change": "…", "rule_key": "…"}]}`; mỗi `rule_key` phải thuộc brief (sai ⇒ `ContractAIError`);
    state `outline`.
  - `edit_outline(ws, item_id, *, actor, outline: dict, expected_version) -> Item` — về `outline`, xóa `draft`, `check`.
  - `DRAFT_PROMPT = "w05-appendix-draft-1"`; `write_draft(ctx, item_id, *, actor) -> Item` — LLM viết theo outline;
    trả `{"title", "articles": [{"text", "citations": [{"kind": "law"|"contract", "ref", "quote"}]}]}`; trích dẫn kiểm bằng
    `quote_ok` với text luật/hợp đồng; điều thiếu trích dẫn hợp lệ ⇒ `payload.draft.articles[i].uncited = True` và metric
    `appendix.uncited`; state `draft`; nhãn `payload.label = "Nội dung do AI soạn — chưa duyệt"`.
  - `edit_draft(ws, item_id, *, actor, draft: dict, expected_version) -> Item` — về `draft`, xóa `check`.
  - `check_draft(ctx, item_id) -> Item` — in-memory: `copy_for_version(parent, "w05-tmp-…", now)`, `append_appendix(c, [PageText(None, text)], text.encode(), title, now)`,
    `extract_part_facts(llm, c, part, extra_fields=catalog.context.extract_fields)`, `reopen_changed_fields`, `check_contract(llm, c, document_kind=…, only_units=[uid mới], day=check_day, user_facts=…)`;
    **không** `ContractStore.add`. Đạt ⇔ mọi `rule_key` của brief không còn `FAIL` và không có `FAIL` mới so với kết quả
    trước. Đạt ⇒ `checked`; trượt ⇒ giữ `draft`, `payload.check = {"passed": False, "still_failing": [...], "new_failures": [...]}`.
  - `approve_amendment(ws, item_id, *, actor, note) -> Item` — chỉ từ `checked`; payload thêm `{"approved_by", "approved_at"}`,
    nhãn đổi `"Nội dung do AI soạn, đã duyệt bởi <actor> ngày <dd/mm/yyyy>"`.
  - `reject_amendment(ws, item_id, *, actor, reason) -> Item`.
  - `publish_amendment(ws, item_id, *, actor) -> tuple[str, bytes]` — chỉ từ `approved` ⇒ `published`; trả
    `(tên file .md, nội dung)` gồm nhãn, các điều, danh sách trích dẫn. Trạng thái khác ⇒ `InvalidTransition`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_outline_edit_invalidates_draft_and_check(ctx, checked_item):
    it = edit_outline(ctx.ws, checked_item, actor="tung", outline={"items": [ONE]}, expected_version=v(checked_item))
    assert it.state == "outline" and it.payload["draft"] is None and it.payload["check"] is None
    with pytest.raises(InvalidTransition):
        approve_amendment(ctx.ws, checked_item, actor="tung", note="ok")

def test_check_fails_when_violation_remains(ctx, draft_item_keeps_low_salary): ...   # state giữ "draft", still_failing có wage.min_wage/r1
def test_check_passes_and_contract_store_untouched(ctx, draft_item_raises_salary):
    n = len(list_contracts(ctx))
    it = check_draft(ctx, draft_item_raises_salary)
    assert it.state == "checked" and len(list_contracts(ctx)) == n
def test_uncited_article_marked(ctx, ...): ...
def test_unapproved_cannot_publish(ctx, checked_item): ...    # publish từ checked -> InvalidTransition
def test_edit_after_approve_requires_reapproval(ctx, approved_item): ...   # edit_draft -> state "draft"
def test_published_file_has_label_and_citations(ctx, approved_item): ...
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): luồng soạn phụ lục sửa đổi có duyệt (W05)`

---

### Task 12: Nối chuỗi sau công bố + monitor + CLI + lập lịch

**Files:**
- Create: `src/rag/watch/monitor.py`, `src/rag/watch/__main__.py`
- Modify: `src/rag/watch/__init__.py` (`after_release`)
- Test: `tests/test_watch_chain.py`, `tests/test_watch_monitor.py`

**Interfaces:**
- Consumes: mọi task trước.
- Produces:
  - `after_release(ctx, old: Release, new: Release) -> dict` — `mark_stale`; nếu bộ luật đổi (`legal_snapshot_id` khác):
    `compute_impact` + `create_pack_changes` cho touch `value_source`; nếu chỉ gói đổi: `recheck_all(new.release_id)` cho các
    `impact` đang `open` của bản luật trước đó (chuyển `release_id` sang bản mới). `W05Context.on_published` mặc định gọi
    hàm này (kèm `old` = release cha).
  - `monitor_summary(ctx, *, cycle_minutes: int) -> dict` — `{"last_run": {...}, "late": bool (quá 2 chu kỳ), "source_errors": n,
    "queue": {kind: {"count", "oldest_hours"}}, "last_gate": {...}, "uncited": n, "llm": {"calls", "errors_by_kind", "latency_p50", "tokens"},
    "alerts_open": n, "impacted_contracts": n}`.
  - CLI `python -m rag.watch`:
    `detect [--replay FILE]`, `loop --every MINUTES [--replay FILE]` (vòng lặp `run_detection` + ngủ; Ctrl+C dừng),
    `items [--kind K]`, `approve ITEM --note N`, `reject ITEM --reason R`, `releases`, `rollback RELEASE --reason R`
    (sau rollback chạy `run_probes` trên snapshot mới và so với `gate_report.probes.cand` đã lưu của bản đích; lệch ⇒
    in lỗi, exit 1), `monitor`. Actor = `USERNAME`/`USER` như `rag.legal.__main__._user`.

- [ ] **Step 1: Viết test hỏng**

```python
def test_full_chain_replay(ctx_demo):  # LLM giả cho pack + outline + draft + extract
    run_detection(ctx_demo.ws, ctx_demo.snapshots, ReplaySource(REPLAY), mode="replay")
    law = ctx_demo.ws.list(kind="law_change")[0]
    approve_law_change(ctx_demo, law.item_id, actor="tung", note="ok")
    pack = ctx_demo.ws.list(kind="pack_change")[0]
    approve_pack_change(ctx_demo, pack.item_id, actor="tung", note="ok")
    states = {i.contract_id: i.state for i in ctx_demo.ws.list(kind="impact")}
    assert states["demo-low"] == "action_needed" and states["demo-high"] == "info"
    assert "demo-expired" not in states

def test_rollback_restores_probes(ctx_demo): ...   # sau chuỗi trên, rollback về r-0001 -> probes khớp, packs_root về set-0000
def test_monitor_counts(ctx_demo): ...
def test_cli_detect_replay(tmp_path, capsys): ...
```

- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS.**
- [ ] **Step 5: Commit** `feat(team-4.2): nối chuỗi W05, monitor, CLI và vòng lặp theo lịch`

---

### Task 13: API W05

**Files:**
- Create: `ui/w05_api.py`
- Modify: `ui/server.py:1416-1446` (thêm `*w05_api.routes`; khởi động: `open_context(...)`, `releases.activate()`,
  `on_published` = `after_release` + `get_backend().runtime()[1].reindex()` + `sync_legal_graph`; tùy chọn vòng lặp nền
  khi `W05_WATCH_EVERY_MIN` đặt)
- Test: `tests/test_w05_api.py` (Starlette `TestClient`, như `tests/test_contract_versions_api.py`)

**Interfaces:**
- Produces (JSON; lỗi nghiệp vụ ⇒ 400 `{"error": "…"}`; `StaleItemError` ⇒ 409; không tìm thấy ⇒ 404):
  - `GET /api/w05/items?kind=&state=` → `[{item}]`; `GET /api/w05/items/{id}` → `{item, audit: [...]}`
  - `POST /api/w05/items/{id}/edit` body `{actor, expected_version, ...}` (khóa theo loại: `edits` | `proposal` | `brief` | `outline` | `draft`)
  - `POST /api/w05/items/{id}/approve` `{actor, note}`; `POST /api/w05/items/{id}/reject` `{actor, reason}`
  - `POST /api/w05/items/{id}/outline` `{actor}`; `POST /api/w05/items/{id}/draft` `{actor}`; `POST /api/w05/items/{id}/check` `{actor}`
  - `POST /api/w05/items/{id}/answer` `{actor, answers}`; `GET /api/w05/items/{id}/download` → file `.md`
  - `POST /api/w05/detect` `{actor, replay?: bool}` (replay đọc `w05_dir/"replay.json"`)
  - `GET /api/w05/releases`; `POST /api/w05/releases/{id}/rollback` `{actor, reason}` → `{release, probes: {passed, diff}}`
  - `GET /api/w05/alerts`; `POST /api/w05/alerts/{id}/close` `{actor}`
  - `GET /api/w05/monitor`
  - Mọi lời gọi LLM/ghi chạy qua `run_in_threadpool` như `contracts_api._call`.

- [ ] **Step 1: Viết test hỏng** — mỗi route ít nhất một ca thành công và: reject thiếu lý do ⇒ 400; sửa với
  `expected_version` cũ ⇒ 409; download mục chưa `approved` ⇒ 400.
- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt.** - [ ] **Step 4: PASS** + `pytest tests/test_contracts_api.py tests/test_contract_studio.py -q`.
- [ ] **Step 5: Commit** `feat(team-4.2): API duyệt/giám sát W05`

---

### Task 14: Trang "Thay đổi luật" trong Contract Studio (`#w05`)

**Files:**
- Create: `contract-studio/src/ChangeDesk.tsx`, `contract-studio/src/live/w05.ts`, `contract-studio/src/live/w05.test.ts`
- Modify: `contract-studio/src/main.tsx` (hash `#w05` → `<ChangeDesk />`), thêm liên kết trong header của `App.tsx`

**Interfaces:**
- Consumes: API Task 13.
- Produces: `live/w05.ts` — kiểu `W05Item`, `W05Release`, `Monitor`; hàm `listItems`, `getItem`, `editItem`, `approve`,
  `reject`, `proposeOutline`, `writeDraft`, `checkDraft`, `answer`, `detect`, `releases`, `rollback`, `monitor`, `alerts`;
  hàm thuần `allowedActions(item: W05Item): Action[]` (theo bảng `TRANSITIONS` của Task 3 — chép tay, test giữ đồng bộ).

Bố cục (bốn tab): **Chờ duyệt** (lọc loại; danh sách trái, chi tiết phải: diff/bằng chứng/biểu mẫu sửa theo loại, nút
theo `allowedActions`, ô lý do bắt buộc khi từ chối, lịch sử audit dưới cùng) · **Cảnh báo** · **Bản phát hành** (bảng +
nút rollback có ô lý do, hiện kết quả probes) · **Monitor** (ô số liệu của `monitor_summary`). Mục `pack_change` hiện diff
YAML kỳ cũ/kỳ mới cạnh câu trích, ô sửa từng giá trị. Mục `amendment` có ba ô sửa (brief, outline, nháp) và nhãn nội dung AI.

- [ ] **Step 1: Viết test hỏng** `live/w05.test.ts`: `allowedActions` cho mỗi `(kind, state)` khớp bảng; `checked` có
  `approve`, `draft` không có `approve`, `approved` có `download`.
- [ ] **Step 2: FAIL** — `cd contract-studio && npm test`.
- [ ] **Step 3: Cài đặt** trang; `npm run check` không lỗi; `npm run build`.
- [ ] **Step 4: PASS** (`npm test`), mở `/contract-studio/#w05` trên server chạy dữ liệu demo, đi một vòng duyệt.
- [ ] **Step 5: Commit** `feat(team-4.2): trang duyệt thay đổi luật W05 trong Contract Studio`

---

### Task 15: Dữ liệu demo + README vận hành + báo cáo

**Files:**
- Create: `scripts/w05_demo_setup.py`, `docs/W05_VAN_HANH.md`, `../../reports/week-05/team-4.2/report.md`
- Modify: `../../weeks/week-05/team-4.2-TRACKER.md`, `../../reports/week-05/team-4.2/README.md`
- Test: `tests/test_w05_demo_setup.py`

**Interfaces:**
- Produces: `python scripts/w05_demo_setup.py --w05-dir data/team-4.2/w05-demo --legal-dir data/team-4.2/legal-demo`:
  1. Chép kho luật hiện hành sang `legal-demo`, dựng snapshot **không có** `nghi-dinh:293/2025/NĐ-CP` (xóa văn bản, quan
     hệ, thao tác có nguồn đó, `build_all`); ghi `replay.json` chứa văn bản + quan hệ đã gỡ.
  2. Bộ gói nền `set-0000` = gói repo bỏ kỳ `2026-01-01` của `wage.min_wage/r1`.
  3. 6 hợp đồng lao động demo (`persist=True`) sinh từ một mẫu văn bản, với `facts`/oplog dựng sẵn và `concept_check` lưu
     sẵn (chạy `check_contract(rules_only=...)` bằng LLM giả để có kết quả nền, không gọi LLM thật):
     `demo-low` (5 000 000, vùng I, ký 2025-06-01, 36 tháng → FAIL sau đổi), `demo-high` (6 000 000), `demo-expired`
     (ký 2024-01-01, 12 tháng), `demo-noregion` (không vùng lương), `demo-indefinite` (không xác định thời hạn, 5 000 000),
     `demo-labor-6m` (5 000 000, ký 2025-10-01, 6 tháng → hết hạn 2026-04-01, vẫn còn hiệu lực ngày 2026-01-01).
  5. Kịch bản conflict: `replay-conflict.json` chứa một văn bản giả (đánh dấu rõ "DEMO") có thao tác sửa cùng điều khoản,
     cùng ngày hiệu lực với một thao tác đã có ⇒ `status.py` gắn `conflicted`; mục `law_change` hiện lý do xung đột, người
     duyệt phải chọn bỏ một thao tác (`op_decisions`) mới duyệt được.
  4. In lệnh chạy server với biến môi trường trỏ tới thư mục demo.
- `W05_VAN_HANH.md`: cài đặt, biến môi trường (`W05_WATCH_EVERY_MIN`, thư mục demo), quy trình duyệt từng loại mục, đọc
  monitor, khi cổng chặn thì làm gì, rollback + kiểm tra, sao lưu (thư mục `w05/` + `legal/snapshots` + `contracts/`),
  chép gói đã duyệt về repo (`data/.../packs/<set>/` → `src/rag/rules/packs/`, commit), giới hạn đã biết.
- `report.md`: theo `templates/WEEKLY-REPORT.md`; số liệu chỉ từ lần chạy thật (đề xuất gói LLM so với đáp án thật, số
  hợp đồng bị ảnh hưởng, kết quả cổng, rollback, chi phí LLM). Không điền số chưa chạy.
- Tracker: điền owner theo khối (Khánh: Task 5–6; Huy: Task 2, 4, 8; Tú/Tuấn: Task 14–15 phần dữ liệu demo; Tùng: còn lại),
  reviewer, trạng thái, bằng chứng commit.

- [ ] **Step 1: Viết test hỏng** — `test_demo_setup_builds_replay_baseline(tmp_path)` trên kho nhỏ có văn bản giả đóng vai
  293/2025: snapshot demo không có văn bản đó, `replay.json` có, bộ gói nền không có kỳ đó, 6 hợp đồng có `concept_check`.
- [ ] **Step 2: FAIL.** - [ ] **Step 3: Cài đặt + viết tài liệu.** - [ ] **Step 4: PASS**; chạy thật script trên kho thật;
  chạy `python -m rag.watch detect --replay ...` → 1 mục `law_change`.
- [ ] **Step 5: Diễn tập demo đầy đủ bằng LLM thật** (một lần, ghi chi phí): phát hiện → duyệt luật → đề xuất gói (so với
  `GOLD`) → duyệt gói → soát lại → phụ lục → kiểm tra → duyệt → tải về → rollback + probes. Kịch bản chặn: sửa giá trị
  Vùng I sai rồi duyệt ⇒ cổng rule chặn. Ghi kết quả vào `report.md` + `../../evals/team-4.2/results/w05/`.
- [ ] **Step 6: Chạy toàn bộ test** `pytest -q` — so danh sách lỗi với danh sách lỗi có sẵn trước W05 (memory
  `w04-contract-versions`); không thêm lỗi mới. Cập nhật file hạn chế W05 (`reports/week-05/team-4.2/han_che/tung.md`).
- [ ] **Step 7: Commit** `docs(team-4.2): dữ liệu demo, README vận hành, báo cáo W05`

---

## Lịch

| Ngày | Task |
|---|---|
| 1 (30/11) | 1, 2, 3, 4 |
| 2 (01/12) | 5, 6, 7 |
| 3 (02/12) | 8, 9, 10 |
| 4 (03/12) | 11, 12, 13 |
| 5 (04/12) | 14, 15 |

Trễ thì cắt theo thứ tự: Task 14 thu gọn (chỉ tab Chờ duyệt + Bản phát hành) → Task 9 thay bằng sửa tay có duyệt
(`edit_pack_change` với đề xuất rỗng) → vòng lặp nền (Task 12) → monitor chi tiết.
