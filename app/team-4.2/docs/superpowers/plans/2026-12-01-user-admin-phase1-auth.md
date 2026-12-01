# Đợt 1 — User / Admin, đăng nhập, sở hữu: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Đăng nhập thật (tài khoản cục bộ, mật khẩu băm scrypt, cookie phiên ký), phân quyền User / Admin **phía server** theo bảng chính sách mặc định-từ-chối, hợp đồng có chủ sở hữu, giao diện tách User / Admin.

**Architecture:** Một module `ui/access.py` giữ tài khoản, phiên, bảng chính sách và hàm `secure(routes)` bọc từng route (401/403/404 trước khi vào handler). Chủ sở hữu hợp đồng (`Contract.owner_id`), bản nháp hồ sơ (`did`) và mục W05 (`item_id`) được tra bằng "bộ tra chủ" do `server.py` đăng ký. Danh tính lấy từ phiên, thay mọi chữ do client gửi (`by`, `actor`, `reviewer`). Các module route (`contracts_api`, `w05_api`, …) vẫn dùng được riêng lẻ trong test; `server.py` mới là nơi lắp bọc.

**Tech Stack:** Python 3.12, Starlette (`SessionMiddleware`, cần `itsdangerous`), SQLite, `hashlib.scrypt`, pytest, React/Vite (`contract-studio`), HTML tĩnh (`ui/*.html`).

**Spec:** `docs/superpowers/specs/2026-12-01-user-admin-law-update-design.md` (§4 Đợt 1, §5, §6, §7 mục 3/4/7/8/10). Plan Đợt 0: `docs/superpowers/plans/2026-12-01-user-admin-phase0-safety.md` (đã xong).

## Global Constraints

- Python: chạy test bằng `.venv/Scripts/python.exe -m pytest <file> -q` từ `app/team-4.2`; **chỉ chạy các file test được nêu**, không chạy cả bộ (RAM / đĩa). Không dựng embedding thật, không khởi động server (`ui/server.py`) trong khi làm.
- Mọi thông báo lỗi / chữ hiển thị cho người dùng bằng tiếng Việt, cùng giọng với code hiện có.
- **Không có mật khẩu mặc định** trong mã, test (ngoài mật khẩu giả cho test), Dockerfile, compose. Không in / log mật khẩu hay băm. Tài khoản đầu tiên chỉ tạo từ biến môi trường `ADMIN_USERNAME` + `ADMIN_PASSWORD` (và tùy chọn `DEMO_USER_USERNAME` + `DEMO_USER_PASSWORD`); thiếu thì không tạo, chỉ ghi cảnh báo.
- Tên người dùng: chữ thường `[a-z0-9_.-]{3,32}` (chuẩn hóa về chữ thường trước khi lưu / so); cấm `system`, `scheduler`; mật khẩu tối thiểu 8 ký tự. Vai trò chỉ `admin` hoặc `user`.
- Mã trạng thái: chưa đăng nhập → API 401 `{"error": ...}`, trang HTML 302 `/login?next=<đường dẫn>`; sai vai trò → 403; tồn tại nhưng không phải chủ (hoặc không tồn tại) → **404**, cùng thông điệp như "không tồn tại" (không lộ tồn tại).
- Cookie phiên: tên `rag_session`, `httponly`, `samesite=lax`, `https_only` = `COOKIE_SECURE=1`, `max_age` 43200 s; chỉ lưu tên người dùng, **vai trò tra lại từ kho tài khoản mỗi request** (đổi vai trò / khóa tài khoản có hiệu lực ngay).
- Admin **không** đọc nội dung hợp đồng: route theo hợp đồng chỉ mở cho vai trò `user` (spec §7.8).
- Commit theo nhịp từng task; thông điệp commit kết thúc bằng dòng `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Không push, không merge.
- Không thêm regex / heuristic mới ngoài những gì tác vụ cần (quy ước chủ dự án).

## Review Focus

- Cookie bị sửa / hết hạn / thuộc tài khoản đã khóa hoặc đã xóa ⇒ 401 gọn, không 500, không rơi về "đã đăng nhập".
- Thêm một route mới mà quên khai báo chính sách ⇒ lỗi ngay lúc lắp ứng dụng (và test), không phải mở mặc định.
- Tên người dùng viết hoa / thường, trùng sau chuẩn hóa ⇒ coi là một tài khoản; `Admin` không tạo được tài khoản `admin` thứ hai.
- Luồng SSE (soát hợp đồng, chat stream) của người không phải chủ: bị chặn (404) **trước** khi bắt đầu stream, không rò sự kiện nào.
- Đăng xuất làm cookie cũ vô hiệu với phía server (phiên cũ không dùng lại được sau `logout`), và đăng nhập đổi phiên (không giữ phiên cũ).
- Hợp đồng cũ chưa có chủ (`owner_id=None`) không hiện cho bất kỳ User nào cho tới khi được gán.

## Giao diện dùng chung giữa các task (đã chốt)

```python
# ui/access.py
ROLES = ("admin", "user")
RESERVED = frozenset({"system", "scheduler"})

@dataclass(frozen=True)
class Principal:
    username: str
    role: str                                  # "admin" | "user"

class UserStore:                               # SQLite <auth_dir>/users.sqlite
    def __init__(self, path: Path) -> None: ...
    def create(self, username: str, password: str, role: str) -> Principal   # ValueError tiếng Việt: tên sai/cấm/trùng, mật khẩu < 8, vai trò sai
    def verify(self, username: str, password: str) -> Principal | None       # luôn băm một lần dù tên không có (đều thời gian); tài khoản khóa -> None
    def get(self, username: str) -> Principal | None                         # None nếu không có hoặc đã khóa
    def set_password(self, username: str, password: str) -> None
    def set_disabled(self, username: str, disabled: bool) -> None
    def list(self) -> list[Principal]

def bootstrap_users(store: UserStore, env: Mapping[str, str]) -> list[str]   # tên đã tạo; bỏ qua nếu đã có; ghi cảnh báo (không in mật khẩu) khi thiếu / sai

class Unauthorized(Exception): ...             # chưa đăng nhập
def principal_of(request) -> Principal | None  # request.scope["principal"]
def require_principal(request) -> Principal    # raise Unauthorized

class Owned(NamedTuple):
    owner: str | None                          # tên người dùng chủ sở hữu; None = chưa có chủ
    kind: str | None = None                    # chỉ mục W05: loại mục ("amendment", "law_change", ...)

class Rule(NamedTuple):
    roles: frozenset[str]
    owner: str | None = None                   # None | "cid" | "did" | "item"  (tên tham số đường dẫn: cid / did / item_id)
    page: bool = False                         # True: chưa đăng nhập / sai vai trò -> chuyển hướng thay vì JSON

PUBLIC: Final = ...                            # sentinel Rule cho login, health, tĩnh
POLICY: dict[str, Rule | PUBLIC]               # khóa = mẫu đường dẫn của Route (vd. "/api/contracts/{cid}/facts")

def secure(routes, *, owners: Mapping[str, Callable[[str], Owned]], policy=POLICY) -> list:
    """Bọc từng Route / Mount; thiếu chính sách => raise UnclassifiedRoute (tên đường dẫn)."""

def configure(*, auth_dir: Callable[[], Path], env: Mapping[str, str] | None = None) -> None   # server đăng ký; dựng lười lần gọi đầu
def reset_for_tests() -> None
```

Bộ tra chủ (`owners`): `"cid"` → `Owned(contract.owner_id)`; `"did"` → `Owned(owner của bản nháp hồ sơ)`; `"item"` → `Owned(owner của hợp đồng của mục, kind)` hoặc `Owned(None, kind)` khi mục không gắn hợp đồng. Mỗi bộ tra `raise KeyError` khi không tồn tại.

Quy tắc quyết định (`secure`): (1) chính sách `PUBLIC` → cho qua; (2) chưa có principal → 401 / 302; (3) vai trò ∉ `rule.roles` → 403 (trang: 302 về `/` hoặc `/admin` theo vai trò); (4) `rule.owner` → tra chủ: `KeyError` → 404; `user`: cần `owned.owner == username` **và** (`owned.kind` là `None` hoặc `"amendment"`), nếu không 404; `admin`: GET được mọi mục; phương thức ghi lên mục `kind == "amendment"` → 403 (Admin chỉ xem phụ lục).

Cấu hình môi trường: `AUTH_DIR` (mặc định `<data_dir>/auth`), `SESSION_SECRET` (mặc định sinh ngẫu nhiên 32 byte, lưu `<auth_dir>/session.key`, tạo một lần), `COOKIE_SECURE`, `CORS_ORIGINS` (đã có), `ALLOWED_HOSTS` (tùy chọn; có đặt thì kiểm Host, mặc định không kiểm vì cookie đã khóa theo host).

---

### Task 1: `Contract.owner_id` và kho hợp đồng

**Files:**
- Modify: `src/rag/contracts/models.py`, `src/rag/contracts/store.py`, `src/rag/contracts/versions.py` (`copy_for_version`)
- Test: `tests/test_contracts_store_owner.py` (mới)

**Interfaces:**
- Produces: `Contract.owner_id: str | None = None` (sau `lineage`); `ContractStore.owner(cid) -> str | None` (`KeyError` nếu không có); `ContractStore.adopt_unowned(owner_id: str) -> list[str]` (gán cho mọi hợp đồng đã lưu và đang trong bộ nhớ chưa có chủ; trả danh sách mã đã gán; lưu đĩa với bản `persist`).

- [ ] **Step 1: Viết test đỏ** — `test_owner_roundtrips_through_disk` (lưu `persist=True`, `ContractStore(root)` mới đọc lại có `owner_id`); `test_legacy_file_without_owner_loads_as_none` (JSON thiếu khóa `owner_id`); `test_copy_for_version_inherits_owner`; `test_owner_of_missing_contract_raises_keyerror`; `test_adopt_unowned_assigns_only_unowned` (hợp đồng đã có chủ khác giữ nguyên, trả đúng danh sách, lưu đĩa).
- [ ] **Step 2: Chạy** `pytest tests/test_contracts_store_owner.py -q` → FAIL (thuộc tính / hàm chưa có).
- [ ] **Step 3: Cài đặt** thêm trường vào dataclass; `_dump` ghi `owner_id`, `_load` đọc `d.get("owner_id")`; `copy_for_version` giữ nguyên chủ (deepcopy đã mang theo — kiểm bằng test, không thêm code thừa); `owner()` và `adopt_unowned()` dưới khóa `self._lock`.
- [ ] **Step 4: Chạy** file mới + `tests/test_contracts_store*.py` hiện có và `tests/test_contract_versions*.py` (không đổi hành vi) → PASS.
- [ ] **Step 5: Commit** `feat(team-4.2): hợp đồng có chủ sở hữu (owner_id)`.

---

### Task 2: Tài khoản — `UserStore`, băm scrypt, tạo tài khoản từ môi trường

**Files:**
- Create: `ui/access.py` (phần tài khoản), `ui/manage_users.py` (CLI)
- Modify: `pyproject.toml` (thêm `"itsdangerous"` vào `dependencies`)
- Test: `tests/test_access_users.py` (mới)

**Interfaces:**
- Produces: `Principal`, `UserStore`, `bootstrap_users`, `RESERVED`, `ROLES` đúng chữ ký ở mục "Giao diện dùng chung". Định dạng băm lưu: `scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>` (n=2**14, r=8, p=1, dklen=32, muối 16 byte ngẫu nhiên).
- `ui/manage_users.py`: `python ui/manage_users.py create <tên> <vai trò>` / `set-password <tên>` / `disable <tên>` / `enable <tên>` / `list`; mật khẩu đọc bằng `getpass` hoặc biến môi trường `NEW_PASSWORD` (không nhận làm đối số dòng lệnh); thư mục theo `AUTH_DIR`.

- [ ] **Step 1: Viết test đỏ** — `test_create_and_verify`; `test_verify_wrong_password_and_unknown_user_return_none`; `test_username_is_case_insensitive_and_unique` (`Admin` rồi `admin` → `ValueError`); `test_reserved_and_invalid_usernames_rejected` (`system`, `scheduler`, `ab`, tên có khoảng trắng / dấu `/`); `test_short_password_rejected`; `test_unknown_role_rejected`; `test_hash_is_not_plaintext_and_salted` (hai tài khoản cùng mật khẩu → hai băm khác nhau, cột băm không chứa mật khẩu); `test_disabled_user_cannot_verify_or_get`; `test_set_password_invalidates_old`; `test_bootstrap_creates_admin_and_demo_from_env` (kiểm vai trò); `test_bootstrap_without_env_creates_nothing_and_warns` (caplog có cảnh báo, không chứa mật khẩu); `test_bootstrap_is_idempotent_and_does_not_overwrite_password`; `test_bootstrap_rejects_short_env_password_without_crash`; `test_log_never_contains_password` (caplog).
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt** `UserStore` (SQLite một bảng `users(username PRIMARY KEY, role, pw_hash, disabled, created_at)`, mỗi lần mở dùng kết nối ngắn; `check_same_thread` an toàn), `verify` dùng `hmac.compare_digest` và băm giả khi không có tên. `bootstrap_users` đọc `ADMIN_USERNAME/ADMIN_PASSWORD` (vai `admin`) và `DEMO_USER_USERNAME/DEMO_USER_PASSWORD` (vai `user`). CLI mỏng gọi `UserStore`. Thêm `itsdangerous` vào `pyproject.toml`.
- [ ] **Step 4: Chạy** `pytest tests/test_access_users.py -q` → PASS; thêm một test chạy `ui/manage_users.py create` qua `subprocess` với `AUTH_DIR` tạm và `NEW_PASSWORD`, kiểm `verify` thành công.
- [ ] **Step 5: Commit** `feat(team-4.2): tài khoản cục bộ — băm scrypt, tạo từ biến môi trường`.

---

### Task 3: Phiên đăng nhập, `/api/auth/*`, chặn Origin lạ, giới hạn đoán mật khẩu

**Files:**
- Modify: `ui/access.py` (thêm phần phiên)
- Test: `tests/test_access_session.py` (mới)

**Interfaces:**
- Consumes: `UserStore`, `bootstrap_users` (Task 2).
- Produces: `configure(...)`, `reset_for_tests()`, `principal_of`, `require_principal`, `Unauthorized`, `auth_routes() -> list[Route]` (`POST /api/auth/login` body `{username, password}`; `POST /api/auth/logout`; `GET /api/auth/me` → `{username, role}` hoặc 401; `GET /api/health` → `{"status":"ok"}`), `session_middleware() -> list[Middleware]` (thứ tự: kiểm Origin → `SessionMiddleware` → nạp `scope["principal"]`; Host chỉ kiểm khi có `ALLOWED_HOSTS`). Giới hạn: ≥5 lần sai liên tiếp trong 300 s theo (IP, tên đã chuẩn hóa) → 429 + `Retry-After`, thành công thì xóa bộ đếm.
- Phiên: đăng nhập thành công `session.clear()` rồi ghi `{"u": tên}`; đăng xuất `session.clear()` **và** tăng "đợt phiên" của tài khoản (`session_epoch` lưu ở `UserStore`, nằm trong cookie) để cookie cũ chép lại không dùng được.

- [ ] **Step 1: Viết test đỏ** (ứng dụng Starlette tối thiểu dựng từ `auth_routes()` + `session_middleware()`, thư mục `AUTH_DIR` tạm, mật khẩu giả): `test_login_success_sets_signed_httponly_cookie`; `test_login_wrong_password_401_generic_message` (cùng thông điệp cho sai mật khẩu và tên không tồn tại); `test_me_requires_login`; `test_me_returns_role_looked_up_live` (đổi vai trò / khóa tài khoản giữa hai request → `me` đổi / 401); `test_tampered_cookie_is_401_not_500`; `test_logout_invalidates_old_cookie` (giữ cookie trước logout, gọi lại `me` → 401); `test_login_rotates_session` (cookie sau khi đăng nhập khác cookie trước); `test_throttle_after_five_failures` (lần 6 → 429 kể cả mật khẩu đúng; sau khi hết cửa sổ — dùng đồng hồ tiêm vào — đăng nhập lại được); `test_cross_origin_post_blocked` (`Origin: http://evil.example` → 403 `Origin không hợp lệ`); `test_same_origin_and_missing_origin_post_allowed`; `test_cors_dev_origin_allowed` (`CORS_ORIGINS` mặc định `http://127.0.0.1:5173`); `test_options_preflight_not_blocked`; `test_allowed_hosts_enforced_only_when_configured`; `test_session_secret_persisted_between_restarts` (khởi động lại giữ cookie hợp lệ khi không đặt `SESSION_SECRET`; đặt `SESSION_SECRET` khác → cookie cũ vô hiệu); `test_health_is_public`.
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt** như Interfaces. `session.key` ghi một lần với `os.urandom(32)`. Đồng hồ cho throttle là tham số tiêm được (mặc định `time.monotonic`). Thông điệp 401 đăng nhập: `Sai tên đăng nhập hoặc mật khẩu`.
- [ ] **Step 4: Chạy** `pytest tests/test_access_session.py tests/test_access_users.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(team-4.2): phiên đăng nhập ký, /api/auth, chặn Origin lạ, giới hạn đoán mật khẩu`.

---

### Task 4: Bảng chính sách mặc định-từ-chối, `secure()`, lắp vào `server.py`, trang `/login` và `/admin`

**Files:**
- Modify: `ui/access.py` (thêm `Rule`, `PUBLIC`, `POLICY`, `secure`, `UnclassifiedRoute`), `ui/server.py` (lắp bọc, thứ tự middleware, route `/login`, `/admin`, bộ tra chủ, `configure`), `ui/w05_api.py` (`_ReadyMiddleware` chỉ chạy khi `scope["principal"]` có)
- Create: `ui/login.html`, `ui/admin.html` (khung tối thiểu: tiêu đề, danh sách liên kết quản trị — `/upload`, `/review`, `/thay-doi-luat` —, tên người dùng, nút đăng xuất; Đợt 5 mở rộng), `tests/auth_helpers.py`
- Test: `tests/test_access_policy.py` (mới); sửa các test dùng `server.app` qua `TestClient` (xem Step 6)

**Interfaces:**
- Consumes: Task 3 (`configure`, `session_middleware`, `auth_routes`, `principal_of`).
- Produces: `POLICY` đầy đủ theo bảng dưới; `secure(...)`; `tests/auth_helpers.py::login_client(app, role="user"|"admin", tmp_path, monkeypatch) -> TestClient` (đặt `AUTH_DIR`, tạo tài khoản giả bằng `UserStore`, `reset_for_tests()`, đăng nhập, trả client đã mang cookie).

Bảng chính sách (khóa = mẫu đường dẫn đang có trong `routes` của `server.py` và các module):

| Vai trò | Mẫu đường dẫn |
|---|---|
| PUBLIC | `/login` (trang), `/api/auth/login`, `/api/health`, `Mount /contract-studio/assets` |
| `{admin, user}` | `/` (trang chat, `page=True`), `/contracts.js` (trang chat nạp), `/api/auth/logout`, `/api/auth/me`, `/api/info`, `/api/chat`, `/doc/{filename:path}`, `/api/doc_content/{filename:path}` (chỉ phục vụ `raw/`, cả hai vai cần xem căn cứ luật), `/api/rules/dossiers`, `/api/rules/dossiers/{did}/scenario/stream` (hồ sơ mẫu, không phải bản nháp của người dùng; **không** `owner`) |
| `{admin}` (trang: `page=True` với trang HTML) | `/admin`, `/upload`, `/upload_legal.js`, `/review`, `/thay-doi-luat`, `/thay-doi-luat/`, `/extracted/{doc_id}`, mọi `/api/legal/*` (kể cả `reviews`, `uploads*`, `jobs`, `reindex`, `pending-base-laws`, `status`), `/api/ingest`, `/api/ingest_reports`, `/api/ingest_reports/{doc_id:path}`, `/api/index/{doc_id}`, `/api/discard/{doc_id}`, `/api/extracted/{doc_id}/download`, `/api/page_image/{doc_id}/{page}`, `/api/w05/detect`, `/api/w05/releases`, `/api/w05/releases/{release_id}/rollback`, `/api/w05/releases/{release_id}/reprocess`, `/api/w05/monitor`, `/api/w05/alerts/{alert_id:int}/close` |
| `{user}` | `/contracts` (trang), `/contracts/ask`, `/contract_ask.js`, `/contract_qa.js`, `/contract-studio`, `/contract-studio/`, `/api/contracts` (POST tạo, GET danh sách), `/api/contract-studio/upload/stream`, `/api/contract-studio/dossier/upload/stream`, `/api/contract-studio/dossier/meta`; có `owner="cid"`: `/api/contracts/{cid}` và mọi `/api/contracts/{cid}/...` (party, sign-date, save, layout, facts, concept-check*, ask/stream, studio*, additions*, versions, studio/compare); có `owner="did"`: `/api/contract-studio/dossier/{did}/analyze/stream` |
| `{admin, user}` + `owner="item"` | `/api/w05/items/{item_id}` (GET), `.../edit`, `.../approve`, `.../reject`, `.../answer`, `.../outline`, `.../draft`, `.../check`, `.../publish`, `.../download` |
| `{admin, user}` (lọc trong handler, Task 6) | `/api/w05/items`, `/api/w05/alerts` |

`/` (trang chat) cho **cả hai** vai trò (Admin dùng chat để thử luật). Implementer đối chiếu bảng với `app.routes` thật và điền **mọi** mẫu — test phân loại sẽ liệt kê phần thiếu.

- [ ] **Step 1: Test đỏ — phân loại đủ**: `test_every_route_of_server_app_is_classified` (duyệt `server.app.routes` đệ quy qua `Mount`; mỗi mẫu phải có trong `POLICY`); `test_secure_raises_for_unclassified_route` (route giả không có chính sách → `UnclassifiedRoute` kèm tên đường dẫn); `test_policy_has_no_stale_entries` (không mục thừa không còn route).
- [ ] **Step 2: Test đỏ — hành vi** (dùng `server.app` thật + `login_client`; bộ tra chủ có thể được thay bằng bản giả đăng ký qua `server`/`access` trong test): `test_anonymous_api_is_401_and_page_is_302_to_login_with_next`; `test_user_calling_each_admin_route_is_403` (tham số hóa trên mọi mẫu `{admin}` dạng API; dùng giá trị giả cho `{...}`); `test_admin_calling_contract_routes_is_403` (Admin không đọc hợp đồng); `test_user_page_for_admin_redirects_home`; `test_owner_mismatch_is_404_and_same_body_as_missing` (hai request, hai nội dung 404 giống nhau); `test_owner_streaming_route_blocked_before_stream` (POST `/api/contracts/{cid}/ask/stream` của người khác → 404 JSON, không `text/event-stream`); `test_public_routes_need_no_login` (`/login`, `/api/health`, `/api/auth/login`, tài nguyên `/contract-studio/assets/...` — 404 nếu thiếu file thì vẫn không phải 401); `test_cors_preflight_unauthenticated_ok`; `test_ready_middleware_skipped_for_anonymous` (`ensure_ready` không được gọi khi chưa đăng nhập).
- [ ] **Step 3: Chạy** → FAIL.
- [ ] **Step 4: Cài đặt** `Rule`/`PUBLIC`/`POLICY`/`secure` (bọc endpoint của `Route`, bọc `Mount` bằng ASGI nhỏ; giữ nguyên `name`, `methods`, `path`); trong `server.py`: `routes = secure([...*routes cũ, *access.auth_routes(), Route("/login"), Route("/admin")], owners={...})`; `middleware = [CORS, *access.session_middleware(), w05 ready]`; `access.configure(auth_dir=...)` lười (`AUTH_DIR` hoặc `Settings.load().data_dir / "auth"` — không dựng pipeline). Đăng ký bộ tra chủ: `"cid"` dùng `contracts_api.store().owner`, `"did"` dùng `contract_dossier` (hàm `draft_owner(did)` được Task 5 thêm; ở task này tạm tra qua `_drafts` nếu thiếu, ghi chú), `"item"` dùng `w05_api` (hàm `item_owner(item_id)` Task 6 hoàn thiện; ở task này trả `Owned(None, kind)` nếu W05 tắt → 404 cho User, Admin vẫn đi qua). `ui/login.html`: form tên + mật khẩu, gọi `POST /api/auth/login`, thành công chuyển tới `next` (chỉ nhận đường dẫn nội bộ bắt đầu `/` và không phải `//`), vai `admin` mặc định về `/admin`, `user` về `/`; thông báo lỗi tiếng Việt.
- [ ] **Step 5: Chạy** `pytest tests/test_access_policy.py tests/test_access_session.py -q` → PASS.
- [ ] **Step 6: Sửa các test cũ đi qua `server.app`** (chạy từng file, sửa cho đăng nhập bằng `login_client`, không đổi ý nghĩa kiểm): `tests/test_server_docs.py`, `tests/test_server_ingest_flow.py`, `tests/test_server_hardening.py`, `tests/test_w05_demo_page.py`, `tests/test_temporal_api.py`, `tests/test_pii_boundaries.py`, `tests/test_conversation.py`, `tests/test_answer_presentation.py`, `tests/test_new_store_sync.py`; test nào gọi thẳng hàm handler thì không cần đổi. Báo rõ trong báo cáo file nào đã sửa. `tests/test_dated_agent_e2e.py` (10 lỗi) và `tests/test_warehouse_migration.py` (7/8) đã vỡ sẵn từ trước: không sửa, chỉ ghi nhận số lỗi không tăng.
- [ ] **Step 7: Chạy** toàn bộ các file ở Step 6 + hai file access → PASS (trừ lỗi có sẵn nêu trên, ghi tên).
- [ ] **Step 8: Commit** `feat(team-4.2): chính sách truy cập mặc định từ chối, trang đăng nhập và Admin`.

---

### Task 5: Nối sở hữu vào hợp đồng, studio, hồ sơ, phiên bản, chat

**Files:**
- Modify: `ui/contracts_api.py` (`create`, `handle_create`, `handle_list`, `_by`, handler dùng `by`), `ui/contract_studio.py` (`upload`), `ui/contract_dossier.py` (`create_draft`, `draft_owner`, `upload`), `ui/contract_versions.py` (`prepare` — hợp đồng "other" thừa chủ của bản cha), `ui/server.py` (`handle_chat` kiểm `contract_id`; khóa PII; chuyển hợp đồng cũ)
- Test: `tests/test_ownership_api.py` (mới); cập nhật `tests/test_contracts_api.py`, `tests/test_contract_studio.py`, `tests/test_contract_versions_api.py`, `tests/test_contract_dossier_api.py`, `tests/test_dossier_sse.py`, `tests/test_contracts_graph_api.py`, `tests/test_contracts_verify.py` nếu danh sách / tạo hợp đồng đổi chữ ký

**Interfaces:**
- Consumes: Task 1 (`owner_id`, `adopt_unowned`), Task 3–4 (`principal_of`, `require_principal`, `AsPrincipal` stub).
- Produces: `contracts_api.create(data, filename, persist, *, on_event=None, owner_id=None)`; `contract_dossier.create_draft(files, *, on_event=None, owner=None)` và `draft_owner(did) -> str | None` (`KeyError` nếu không có); `tests/auth_helpers.py::AsPrincipal(app, username, role)` (ASGI nhỏ đặt `scope["principal"]` để test module riêng lẻ, không qua `server.app`).
- `GET /api/contracts` trả thẻ của người đăng nhập: hợp đồng **đã lưu** (`persist=True`) có `owner_id == username`, mỗi họ phiên bản một thẻ (bản mới nhất) như logic cũ; **bỏ tham số `ids`**.
- `by` / `actor` / `reviewer` trong các handler ghi: lấy từ `principal.username`, bỏ qua giá trị client gửi. `contracts_api.USER` giữ làm mặc định cho gọi trực tiếp không qua HTTP.

- [ ] **Step 1: Test đỏ** (`tests/test_ownership_api.py`, dùng `server.app` + `login_client` với hai User `alice`, `bob` và một Admin; hợp đồng tạo bằng các hàm có sẵn với LLM / graph giả như `tests/test_contracts_api.py` đang làm): `test_created_contract_belongs_to_creator` (POST `/api/contracts` → `owner_id` của `alice`); `test_list_returns_only_own_saved_contracts_and_ignores_ids_param` (`bob` gửi `?ids=<mã của alice>` → rỗng); `test_other_user_gets_404_on_every_cid_route` (tham số hóa trên **mọi** mẫu có `{cid}` trong `POLICY`; mỗi cái trả 404 cho `bob`; `alice` không bị chặn bởi lớp truy cập); `test_admin_gets_403_on_cid_routes`; `test_by_comes_from_session_not_body` (POST `party` với body `{"by":"giả mạo"}` → nhật ký thao tác ghi `alice`); `test_studio_upload_sets_owner` ; `test_dossier_draft_owner_enforced` (`bob` gọi `analyze/stream` của draft `alice` → 404); `test_version_draft_and_other_contract_inherit_owner`; `test_chat_with_foreign_contract_id_is_404_before_any_work` (`/api/chat` body `contract_id` của `alice` do `bob` gọi → 404, bộ trả lời không được gọi — dùng spy); `test_admin_chat_with_contract_id_is_403_or_404`; `test_pii_state_keyed_by_user_and_session` (cùng `session_id` hai người dùng → hai `MaskState` khác nhau, không tra chéo); `test_legacy_unowned_contract_hidden_then_adopted` (hợp đồng `owner_id=None` không hiện trong danh sách của ai; sau khi khởi động với `DEMO_USER_USERNAME=alice` được gán cho `alice` và hiện); `test_session_only_contract_reachable_by_id_for_owner_but_not_listed` (`persist=False` truy cập được bằng mã cho chủ, không có trong danh sách).
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt**: `handle_create`/studio `upload`/dossier `upload` đọc `require_principal(request).username` **trước** khi vào thread (không dựa vào contextvar), truyền `owner_id` tường minh; `handle_list` lọc `store().ids()` theo `owner(cid) == username` và `persist` rồi gộp họ như cũ; `_by(request, body)` thay `_by(body)` ở các handler ghi; `handle_chat` kiểm `contract_id` bằng cùng bộ tra chủ và vai `user` (404/403 trước khi chạy), `get_mask_state(f"{username}:{session_id}")`; `draft_owner` + trường `owner` trong `_drafts[did]`; `prepare` đặt `owner_id` cho hợp đồng thành viên; khởi động (`server.py`, lần đầu dùng kho hợp đồng sau `access` sẵn sàng) gọi `adopt_unowned(DEMO_USER_USERNAME)` khi biến có đặt và tài khoản tồn tại, ghi log số hợp đồng đã gán (không in nội dung).
- [ ] **Step 4: Sửa test module cũ** cho khớp: chỗ nào gọi `GET /api/contracts?ids=` hoặc đi qua handler đã đổi thì bọc `AsPrincipal`; không đổi ý nghĩa kiểm.
- [ ] **Step 5: Chạy** `pytest tests/test_ownership_api.py tests/test_contracts_api.py tests/test_contract_studio.py tests/test_contract_versions_api.py tests/test_contract_versions_review.py tests/test_contract_dossier_api.py tests/test_dossier_sse.py tests/test_contracts_graph_api.py tests/test_contracts_verify.py tests/test_access_policy.py -q` → PASS.
- [ ] **Step 6: Commit** `feat(team-4.2): hợp đồng, hồ sơ, phiên bản và chat kiểm chủ sở hữu`.

---

### Task 6: W05 — danh tính từ phiên, User chỉ thấy phụ lục / cảnh báo của mình

**Files:**
- Modify: `ui/w05_api.py` (`_body` ghi đè `actor`, `list_items`, `h_items`, `h_alerts`, `item_owner`, `CONFIG.owner_of_contract`), `ui/server.py` (nối `CONFIG.owner_of_contract = contracts_api.store().owner` lười, đăng ký `"item"`)
- Test: `tests/test_w05_access.py` (mới); cập nhật `tests/test_w05_api.py` (bọc `AsPrincipal`, `actor` lấy từ phiên)

**Interfaces:**
- Consumes: Task 4 (`Owned`, bộ tra `"item"`, quy tắc quyết định), Task 5 (`AsPrincipal`).
- Produces: `w05_api.item_owner(item_id) -> Owned` (`Owned(owner_của_hợp_đồng, item.kind)`; mục không gắn hợp đồng → `Owned(None, item.kind)`; không có → `KeyError`); `w05_api.CONFIG.owner_of_contract: Callable[[str], str | None]`.
- `_body(request)` luôn đặt `body["actor"] = principal.username` (bỏ giá trị client). `list_items`: `user` → chỉ mục `kind == "amendment"` có `contract_id` thuộc mình; `admin` → tất cả. `h_alerts`: `user` → chỉ cảnh báo của hợp đồng mình (tham số `contract_id` lạ → rỗng, không 404); `admin` → tất cả (đã có mã hợp đồng và tham chiếu, không kèm dữ kiện — giữ nguyên trường hiện có, **không** thêm trường dữ kiện).

- [ ] **Step 1: Test đỏ** (`server.app`, W05 bật bằng kho tạm như `tests/test_w05_api.py` dựng): `test_actor_in_audit_is_session_user_not_body` (Admin duyệt mục `law_change` với body `actor:"giả"` → audit ghi tên Admin); `test_user_lists_only_own_amendments` (hai hợp đồng của hai User, một mục `law_change`: `alice` thấy đúng 1 phụ lục của mình); `test_admin_lists_everything`; `test_user_cannot_read_or_touch_law_change_item` (404); `test_user_runs_outline_draft_check_publish_on_own_amendment` (200 qua lớp truy cập; hàm nghiệp vụ giả); `test_user_cannot_touch_other_users_amendment` (404); `test_admin_cannot_mutate_amendment_but_can_read` (GET 200; POST `outline|draft|check|publish|edit|approve|reject|answer` → 403); `test_user_cannot_detect_rollback_reprocess_monitor_releases` (403); `test_user_alerts_filtered_to_own_contracts`; `test_admin_closes_alert_user_cannot` (403 cho User); `test_unknown_item_is_404_for_both_roles`.
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt** như Interfaces; `_actor(body)` giữ (nay luôn có); nối `CONFIG.owner_of_contract` trong `server.py` cạnh `_configure_w05`.
- [ ] **Step 4: Cập nhật `tests/test_w05_api.py`**: dựng ứng dụng bằng `Starlette(routes=w05_api.routes, ...)` bọc `AsPrincipal` (tên dùng đúng tên `actor` mà các assert audit đang kỳ vọng), đổi chỗ truyền `actor` trong body (vẫn được gửi nhưng không còn là nguồn).
- [ ] **Step 5: Chạy** `pytest tests/test_w05_access.py tests/test_w05_api.py tests/test_w05_demo_page.py tests/test_access_policy.py -q` → PASS.
- [ ] **Step 6: Commit** `feat(team-4.2): W05 theo danh tính phiên — User chỉ thấy phụ lục và cảnh báo của mình`.

---

### Task 7: Thông tin kho cho User, tài liệu thường "dùng cho User", upload trùng tên

**Files:**
- Modify: `ui/server.py` (`handle_info`, `_document_source`, `_think_json`, `_think_stream`, `handle_ingest`, route mới `POST /api/admin/docs/{doc_id}/user-visible`), `ui/access.py` (thêm mẫu vào `POLICY`)
- Create: `src/rag/ingest/user_docs.py` (tập `doc_id` do Admin đánh dấu, lưu `<data_dir>/auth/user_visible_docs.json`, ghi nguyên tử)
- Test: `tests/test_user_visible_docs.py` (mới); cập nhật `tests/test_server_ingest_flow.py`

**Interfaces:**
- Produces: `UserVisibleDocs(path)` với `is_visible(doc_id) -> bool`, `set_visible(doc_id, visible: bool) -> None`, `visible_ids() -> frozenset[str]`; `_document_source(role)` — `admin` thấy mọi tài liệu thường (như nay), `user` chỉ tài liệu đã đánh dấu (mặc định không có gì).
- `/api/info`: `admin` nhận đủ như hiện tại cộng cờ `user_visible` mỗi tài liệu; `user` nhận `status`, `legal_docs`, `legal_total`, `legal_ready` (kho luật có phiên bản, đúng như nay) và **không** nhận `docs`, `total_chunks`, `settings`.
- `POST /api/admin/docs/{doc_id}/user-visible` body `{"visible": bool}` → `{"doc_id", "visible"}` (admin; 404 nếu `doc_id` không có trong kho thường).
- Cùng tên file nhưng khác nội dung: `/api/ingest` trả **409** `Đã có tài liệu cùng tên với nội dung khác — hãy đổi tên file rồi nạp lại` (thay cho việc tự đổi tên `stem_<sha8>`; cùng nội dung vẫn dùng lại file cũ) — sửa lỗi "Xem file gốc mở nhầm file" còn tồn từ Đợt 0.

- [ ] **Step 1: Test đỏ**: `test_user_info_hides_docs_and_settings`; `test_admin_info_has_docs_flags`; `test_think_for_user_excludes_unmarked_docs` (spy `run_store_agent`: `chunks` nhận được rỗng cho `user`, đầy đủ cho `admin`; sau khi Admin đánh dấu một tài liệu thì `user` thấy đúng tài liệu đó); `test_mark_requires_admin` (User 403); `test_mark_unknown_doc_404`; `test_visible_docs_persist_roundtrip` (đọc lại từ đĩa; file hỏng → coi như rỗng và ghi log, không crash); `test_ingest_same_name_different_content_is_409_and_keeps_old_file`; `test_ingest_same_name_same_content_reuses_file`.
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt** như Interfaces; chuyển vai trò vào `_document_source` bằng tham số tường minh từ `handle_chat` (đã có principal); bỏ `_unique_raw_path` đổi tên (giữ hàm kiểm "cùng sha → dùng lại").
- [ ] **Step 4: Chạy** `pytest tests/test_user_visible_docs.py tests/test_server_ingest_flow.py tests/test_server_docs.py tests/test_server_hardening.py tests/test_access_policy.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(team-4.2): User chỉ thấy thông tin kho luật; tài liệu thường chỉ vào Think khi Admin đánh dấu`.

---

### Task 8: Giao diện — chat, Contract Studio, `/login`, `/admin`

**Files:**
- Modify: `ui/index.html` (nút "Nạp tài liệu" / "Duyệt kho luật" / "Thay đổi luật" chỉ cho Admin; chip tên người dùng + "Đăng xuất"; nếu `/api/auth/me` trả 401 → `/login?next=/`; khóa `localStorage` có tiền tố tên người dùng; Admin: hộp đánh dấu "dùng cho User" cạnh từng tài liệu thường), `ui/contracts.js` (bỏ `?ids=` và danh sách id trong `localStorage`; khóa `localStorage` có tiền tố), `ui/upload.html`, `ui/review.html` (chip người dùng + đăng xuất; chuyển về `/login` khi 401), `contract-studio/src/App.tsx` (đọc `/api/auth/me`; bỏ liên kết `/thay-doi-luat` với User; 401 → `/login`), `contract-studio/src/components/W05Alerts.tsx` (không liên kết trang Admin, không nút đóng cảnh báo với User), `contract-studio/src/main.tsx` (`#w05` chỉ chuyển trang cho Admin), `contract-studio/src/w05-main.tsx` + `ChangeDesk.tsx` (lấy tên người thực hiện từ `/api/auth/me`, bỏ ô nhập tên và `localStorage 'w05.actor'`), `ui/admin.html`, `ui/login.html`
- Test: `contract-studio/src/live/auth.test.ts` (mới, vitest), `tests/test_ui_pages.py` (mới, kiểm HTML tĩnh qua `server.app`)

**Interfaces:**
- Consumes: `/api/auth/me` → `{username, role}`; `/api/auth/logout`.
- Produces: `contract-studio/src/live/auth.ts`: `fetchMe(): Promise<{username: string; role: "admin" | "user"} | null>` (null khi 401), `logout(): Promise<void>`, `storageKey(base: string, username: string): string` (`${base}:${username}`).

- [ ] **Step 1: Test đỏ**: `auth.test.ts` (`fetchMe` trả `null` khi 401, đối tượng khi 200; `storageKey` ghép đúng; `logout` gọi `POST /api/auth/logout`); `tests/test_ui_pages.py` (User tải `/` → HTML **không** chứa `href`/`onclick` tới `/upload`, `/review`, `/thay-doi-luat` ở khối hiển thị cho User — kiểm bằng phần tử chứa cờ `data-role="admin"` được JS ẩn / hiện; Admin tải `/admin` → 200 và có liên kết ba trang; `/login` tải được khi chưa đăng nhập; `/upload` với User → 302 về `/`).
- [ ] **Step 2: Chạy** `npm run test -- --run` trong `contract-studio` cho `auth.test.ts` và `pytest tests/test_ui_pages.py -q` → FAIL.
- [ ] **Step 3: Cài đặt** như Files. Ràng buộc: ẩn nút bằng phần tử `data-role="admin"` do JS bỏ `hidden` sau khi `me.role === "admin"` (mặc định ẩn, không nháy hiện); mọi `fetch` cũ giữ nguyên đường dẫn; thông báo tiếng Việt.
- [ ] **Step 4: Dựng** `npm run build` trong `contract-studio` (không lỗi TypeScript) và chạy lại hai bộ test.
- [ ] **Step 5: Commit** `feat(team-4.2): giao diện tách User / Admin, đăng nhập và đăng xuất`.

---

### Task 9: Docker, tài liệu vận hành, rà soát tổng

**Files:**
- Modify: `docker/docker-compose.yml`, `docker/docker-compose.build.yml`, `docker/entrypoint.sh`, `docker/README.md`, `docs/W05_VAN_HANH.md`
- Create: `docs/PHAN_QUYEN.md` (đăng nhập, vai trò, bảng chính sách tóm tắt, biến môi trường, đổi / đặt lại mật khẩu bằng `ui/manage_users.py`, sở hữu hợp đồng, hợp đồng cũ chuyển cho người dùng demo, giới hạn đã biết)
- Test: `tests/test_docker_config.py` (mới, đọc file cấu hình dạng văn bản)

- [ ] **Step 1: Test đỏ**: `test_compose_passes_account_env_without_defaults` (compose có `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `DEMO_USER_USERNAME`, `DEMO_USER_PASSWORD`, `SESSION_SECRET` và **không** có giá trị mặc định kiểu `${ADMIN_PASSWORD:-...}`); `test_compose_comment_no_longer_says_app_has_no_login`; `test_entrypoint_warns_when_admin_env_missing` (đoạn `warn` có điều kiện thiếu `ADMIN_PASSWORD`); `test_docs_mention_every_env_var` (mọi biến ở mục "Cấu hình môi trường" của plan xuất hiện trong `docs/PHAN_QUYEN.md`).
- [ ] **Step 2: Chạy** → FAIL.
- [ ] **Step 3: Cài đặt**: compose truyền các biến (không giá trị mặc định cho mật khẩu), sửa chú thích "app không có đăng nhập"; `entrypoint.sh` cảnh báo khi thiếu `ADMIN_PASSWORD` (app vẫn khởi động, nhưng không ai đăng nhập được — ghi rõ); không sinh mật khẩu ở entrypoint. `docs/PHAN_QUYEN.md` + cập nhật `docs/W05_VAN_HANH.md` và `docker/README.md` (cách tạo tài khoản lần đầu).
- [ ] **Step 4: Chạy** `pytest tests/test_docker_config.py -q` → PASS, rồi chạy **toàn bộ** các file test đã nêu ở Task 1–8 một lượt (tổng hợp một lệnh pytest nhiều file) → PASS (trừ hai file lỗi có sẵn, nêu tên).
- [ ] **Step 5: Commit** `docs(team-4.2): phân quyền, biến môi trường tài khoản, Docker không mật khẩu mặc định`.
