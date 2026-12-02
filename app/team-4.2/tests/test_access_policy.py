"""Đợt 1 Task 4: bảng chính sách mặc định-từ-chối, secure(), lắp vào server.app, trang /login và /admin."""
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
import access  # noqa: E402
from access import POLICY, PUBLIC, Owned, Rule, UnclassifiedRoute, secure  # noqa: E402
from tests.auth_helpers import USERNAMES, anonymous_client, login_client, prepare_auth  # noqa: E402

import server  # noqa: E402
import contracts_api  # noqa: E402
import contract_dossier  # noqa: E402
import w05_api  # noqa: E402

GENERIC = "Sai tên đăng nhập hoặc mật khẩu"


def _walk(routes, prefix=""):
    for r in routes:
        path = prefix + r.path
        yield r, path
        children = getattr(r, "routes", None)
        if isinstance(r, Mount) and children:
            yield from _walk(children, path)


def _own_paths():
    return {r.path for r in server.app.routes}


def _fill(path: str) -> str:
    def sub(m):
        return "1" if m.group(0).endswith(":int}") else "x"
    return re.sub(r"\{[^}]+\}", sub, path)


def _methods(route):
    ms = set(route.methods or {"GET", "POST", "PUT", "PATCH", "DELETE"})
    return sorted(ms - {"HEAD", "OPTIONS"})


def _routes_where(pred):
    out = []
    for r in server.app.routes:
        rule = POLICY[r.path]
        if rule is not PUBLIC and pred(rule):
            for m in _methods(r):
                out.append(pytest.param(r.path, m, id=f"{m} {r.path}"))
    return out


# ───────────────────────── phân loại đủ ─────────────────────────

def test_every_route_of_server_app_is_classified():
    paths = {path for _, path in _walk(server.app.routes)}
    missing = sorted(p for p in paths if p not in POLICY)
    assert not missing, f"route chưa có chính sách: {missing}"


def test_policy_has_no_stale_entries():
    paths = {path for _, path in _walk(server.app.routes)}
    stale = sorted(p for p in POLICY if p not in paths)
    assert not stale, f"chính sách thừa, không còn route: {stale}"


def test_secure_raises_for_unclassified_route():
    async def h(request):
        return JSONResponse({})
    with pytest.raises(UnclassifiedRoute) as ei:
        secure([Route("/api/chua-phan-loai", h)], owners={})
    assert "/api/chua-phan-loai" in str(ei.value)
    with pytest.raises(UnclassifiedRoute) as ei:
        secure([Mount("/tinh-moi", StaticFiles(directory=str(ROOT), check_dir=False))], owners={})
    assert "/tinh-moi" in str(ei.value)


def test_secure_keeps_name_methods_and_path():
    async def h(request):
        return JSONResponse({})
    policy = {"/a/{x}": Rule(frozenset({"user"})), "/b": PUBLIC}
    routes = [Route("/a/{x}", h, methods=["GET", "POST"], name="ten-a"), Route("/b", h, name="ten-b")]
    out = secure(routes, owners={}, policy=policy)
    assert [(r.path, r.name, r.methods) for r in out] == [(r.path, r.name, r.methods) for r in routes]


def test_server_routes_keep_names_and_methods():
    by_path = {}
    for r in server.app.routes:
        by_path.setdefault(r.path, []).append(r)
    assert {m for r in by_path["/api/contracts"] for m in r.methods} >= {"GET", "POST"}
    assert [r.name for r in by_path["/api/chat"]] == ["handle_chat"]
    assert by_path["/api/auth/me"][0].methods == {"GET", "HEAD"}


def test_policy_roles_follow_spec_table():
    admin_only = frozenset({"admin"})
    user_only = frozenset({"user"})
    both = frozenset({"admin", "user"})
    assert POLICY["/login"] is PUBLIC and POLICY["/api/health"] is PUBLIC
    assert POLICY["/api/auth/login"] is PUBLIC and POLICY["/contract-studio/assets"] is PUBLIC
    assert POLICY["/"] == Rule(both, page=True)
    assert POLICY["/admin"] == Rule(admin_only, page=True)
    assert POLICY["/api/contracts/{cid}"] == Rule(user_only, owner="cid")
    assert POLICY["/api/contract-studio/dossier/{did}/analyze/stream"] == Rule(user_only, owner="did")
    assert POLICY["/api/w05/items/{item_id}"] == Rule(both, owner="item")
    assert POLICY["/api/rules/dossiers/{did}/scenario/stream"].owner is None
    assert POLICY["/api/w05/items"] == Rule(both) and POLICY["/api/w05/alerts"] == Rule(both)
    assert POLICY["/api/legal/uploads"].roles == admin_only
    assert POLICY["/api/doc_content/{filename:path}"].roles == both
    # mọi route theo hợp đồng chỉ mở cho vai trò user và có bộ tra chủ
    for path, rule in POLICY.items():
        if rule is not PUBLIC and "{cid}" in path:
            assert rule == Rule(user_only, owner="cid"), path


def test_not_found_messages_match_handlers():
    assert access.NOT_FOUND["cid"] == contracts_api.GONE
    with pytest.raises(contract_dossier.UnknownDraft) as ei:
        contract_dossier._draft("khong-co-ma-nay")
    assert access.NOT_FOUND["did"] == str(ei.value)


# ───────────────────────── ma trận quyết định (app giả) ─────────────────────────

def _matrix_app(tmp_path, monkeypatch, owners):
    prepare_auth(tmp_path, monkeypatch)

    async def ok(request):
        return JSONResponse({"ok": True})

    policy = {
        "/c/{cid}": Rule(frozenset({"user"}), owner="cid"),
        "/d/{did}": Rule(frozenset({"user"}), owner="did"),
        "/i/{item_id}": Rule(frozenset({"admin", "user"}), owner="item"),
        "/api/auth/login": PUBLIC, "/api/auth/logout": Rule(frozenset({"admin", "user"})),
        "/api/auth/me": Rule(frozenset({"admin", "user"})), "/api/health": PUBLIC,
    }
    routes = secure(
        [Route("/c/{cid}", ok, methods=["GET", "POST"]), Route("/d/{did}", ok, methods=["POST"]),
         Route("/i/{item_id}", ok, methods=["GET", "POST", "DELETE"]), *access.auth_routes()],
        owners=owners, policy=policy,
    )
    return Starlette(routes=routes, middleware=access.session_middleware())


def _as(app, role):
    from tests.auth_helpers import TEST_PASSWORD
    c = TestClient(app, base_url="http://localhost")
    assert c.post("/api/auth/login", json={"username": USERNAMES[role], "password": TEST_PASSWORD}).status_code == 200
    return c


ME = USERNAMES["user"]
OWNERS = {
    "cid": lambda cid: {"mine": Owned(ME), "theirs": Owned("nguoi-khac"), "legacy": Owned(None)}[cid],
    "did": lambda did: {"mine": Owned(ME), "theirs": Owned("nguoi-khac")}[did],
    "item": lambda i: {
        "amend-mine": Owned(ME, "amendment"), "amend-theirs": Owned("nguoi-khac", "amendment"),
        "law-1": Owned(None, "law_change"), "law-mine": Owned(ME, "law_change"),
        "pack-1": Owned(None, "pack_change"), "nokind": Owned(None),
    }[i],
}


def test_owner_rule_for_user_cid_and_did(tmp_path, monkeypatch):
    c = _as(_matrix_app(tmp_path, monkeypatch, OWNERS), "user")
    assert c.get("/c/mine").status_code == 200
    assert c.post("/c/mine").status_code == 200
    assert c.post("/d/mine").status_code == 200
    for p in ("/c/theirs", "/c/legacy", "/c/khong-co"):
        assert c.get(p).status_code == 404, p
    assert c.post("/d/theirs").status_code == 404 and c.post("/d/khong-co").status_code == 404


def test_owner_rule_for_item_user(tmp_path, monkeypatch):
    c = _as(_matrix_app(tmp_path, monkeypatch, OWNERS), "user")
    assert c.get("/i/amend-mine").status_code == 200
    assert c.post("/i/amend-mine").status_code == 200
    # mục luật / gói không thuộc người dùng, kể cả khi trùng tên chủ
    for p in ("/i/amend-theirs", "/i/law-1", "/i/law-mine", "/i/pack-1", "/i/nokind", "/i/khong-co"):
        assert c.get(p).status_code == 404, p


def test_owner_rule_for_item_admin(tmp_path, monkeypatch):
    c = _as(_matrix_app(tmp_path, monkeypatch, OWNERS), "admin")
    for p in ("/i/amend-mine", "/i/amend-theirs", "/i/law-1", "/i/pack-1", "/i/nokind"):
        assert c.get(p).status_code == 200, p
    # Admin chỉ xem phụ lục: ghi lên phụ lục bị chặn, ghi lên mục luật / gói vẫn được
    for m in ("post", "delete"):
        assert getattr(c, m)("/i/amend-theirs").status_code == 403, m
    assert c.post("/i/law-1").status_code == 200 and c.post("/i/pack-1").status_code == 200
    assert c.get("/i/khong-co").status_code == 404 and c.post("/i/khong-co").status_code == 404


def test_admin_cannot_use_user_only_owner_routes(tmp_path, monkeypatch):
    c = _as(_matrix_app(tmp_path, monkeypatch, OWNERS), "admin")
    assert c.get("/c/mine").status_code == 403 and c.post("/d/mine").status_code == 403


def test_resolver_lookup_error_is_404_and_other_errors_are_not_masked(tmp_path, monkeypatch):
    def lookup(cid):
        raise LookupError(cid)

    def boom(did):
        raise RuntimeError("hỏng thật")

    app = _matrix_app(tmp_path, monkeypatch, {**OWNERS, "cid": lookup, "did": boom})
    c = _as(app, "user")
    assert c.get("/c/a").status_code == 404
    with pytest.raises(RuntimeError):                  # lỗi thật không bị che thành "không tìm thấy"
        c.post("/d/a")


def test_resolver_is_looked_up_at_request_time(tmp_path, monkeypatch):
    owners = dict(OWNERS)
    app = _matrix_app(tmp_path, monkeypatch, owners)
    c = _as(app, "user")
    assert c.get("/c/theirs").status_code == 404
    owners["cid"] = lambda cid: Owned(ME)
    assert c.get("/c/theirs").status_code == 200


def test_secure_requires_a_resolver_for_every_owner_rule(tmp_path):
    async def ok(request):
        return JSONResponse({})
    with pytest.raises(ValueError) as ei:
        secure([Route("/c/{cid}", ok)], owners={}, policy={"/c/{cid}": Rule(frozenset({"user"}), owner="cid")})
    assert "/c/{cid}" in str(ei.value)


# ───────────────────────── hành vi trên server.app thật ─────────────────────────

@pytest.fixture
def owners_fake(monkeypatch):
    fake = {"mine": Owned(ME), "theirs": Owned("nguoi-khac"), "legacy": Owned(None)}

    def resolve(cid):
        return fake[cid]
    monkeypatch.setitem(server._OWNERS, "cid", resolve)
    return fake


def test_anonymous_api_is_401_and_page_is_302_to_login_with_next(tmp_path, monkeypatch):
    c = anonymous_client(server.app, tmp_path, monkeypatch)
    r = c.get("/api/info")
    assert r.status_code == 401 and "error" in r.json()
    assert c.post("/api/chat", json={"query": "x"}).status_code == 401
    assert c.get("/contracts.js").status_code == 401
    r = c.get("/upload", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login?next=" + quote("/upload", safe="")
    r = c.get("/review?x=1&y=2", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login?next=" + quote("/review?x=1&y=2", safe="")
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login?next=%2F"
    for page in ("/admin", "/contract-studio/", "/thay-doi-luat", "/contracts", "/doc/x.pdf"):
        r = c.get(page, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"].startswith("/login?next="), page


@pytest.mark.parametrize("path,method", _routes_where(
    lambda rule: rule.roles == frozenset({"admin"}) and not rule.page and rule.owner is None))
def test_user_calling_each_admin_route_is_403(path, method, tmp_path, monkeypatch):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    r = c.request(method, _fill(path))
    assert r.status_code == 403, (method, path, r.status_code)
    assert "error" in r.json()


@pytest.mark.parametrize("path,method", _routes_where(
    lambda rule: rule.roles == frozenset({"user"}) and not rule.page))
def test_admin_calling_contract_routes_is_403(path, method, tmp_path, monkeypatch):
    c = login_client(server.app, "admin", tmp_path, monkeypatch)
    r = c.request(method, _fill(path))
    assert r.status_code == 403, (method, path, r.status_code)


def test_admin_on_user_pages_is_redirected_to_admin(tmp_path, monkeypatch):
    c = login_client(server.app, "admin", tmp_path, monkeypatch)
    for page in ("/contracts", "/contracts/ask", "/contract-studio", "/contract-studio/"):
        r = c.get(page, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/admin", page


def test_user_page_for_admin_redirects_home(tmp_path, monkeypatch):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    for page in ("/admin", "/upload", "/review", "/thay-doi-luat", "/thay-doi-luat/", "/extracted/abc"):
        r = c.get(page, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/", page


def test_chat_page_is_user_ui_admin_goes_to_console(tmp_path, monkeypatch):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    assert c.get("/", follow_redirects=False).status_code == 200
    a = login_client(server.app, "admin", tmp_path, monkeypatch)
    r = a.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/admin"


def test_admin_page_and_upload_open_to_admin(tmp_path, monkeypatch):
    c = login_client(server.app, "admin", tmp_path, monkeypatch)
    r = c.get("/admin")
    assert r.status_code == 200 and "/upload" in r.text and "/review" in r.text and "/thay-doi-luat" in r.text
    assert c.get("/upload").status_code == 200 and c.get("/review").status_code == 200


def test_owner_mismatch_is_404_and_same_body_as_missing(tmp_path, monkeypatch, owners_fake):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    other = c.get("/api/contracts/theirs")
    missing = c.get("/api/contracts/khong-co-ma-nay")
    legacy = c.get("/api/contracts/legacy")
    assert other.status_code == missing.status_code == legacy.status_code == 404
    assert other.json() == missing.json() == legacy.json() == {"error": contracts_api.GONE}
    assert other.content == missing.content == legacy.content
    # mọi route theo hợp đồng đều qua cùng cổng
    for method, path in (("POST", "/api/contracts/theirs/facts"), ("DELETE", "/api/contracts/theirs"),
                         ("GET", "/api/contracts/theirs/studio"), ("GET", "/api/contracts/theirs/versions"),
                         ("POST", "/api/contracts/theirs/additions")):
        r = c.request(method, path)
        assert r.status_code == 404 and r.json() == {"error": contracts_api.GONE}, path


def test_owner_streaming_route_blocked_before_stream(tmp_path, monkeypatch, owners_fake):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    for path in ("/api/contracts/theirs/ask/stream", "/api/contracts/theirs/concept-check/stream",
                 "/api/contracts/theirs/studio/analyze/stream", "/api/contracts/theirs/studio/report/stream",
                 "/api/contracts/theirs/additions/a1/prepare/stream"):
        r = c.post(path, json={"question": "?"})
        assert r.status_code == 404, path
        assert r.headers["content-type"].startswith("application/json")
        assert "event-stream" not in r.headers["content-type"] and "data:" not in r.text


def test_dossier_draft_of_someone_else_is_404(tmp_path, monkeypatch):
    monkeypatch.setitem(server._OWNERS, "did", lambda did: {"mine": Owned(ME), "theirs": Owned("nguoi-khac")}[did])
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    r = c.post("/api/contract-studio/dossier/theirs/analyze/stream", json={})
    assert r.status_code == 404 and r.json() == {"error": access.NOT_FOUND["did"]}
    assert c.post("/api/contract-studio/dossier/khong-co/analyze/stream", json={}).json() == r.json()


def test_w05_item_routes_use_the_item_resolver(tmp_path, monkeypatch):
    monkeypatch.setitem(server._OWNERS, "item", lambda i: {"a": Owned(ME, "amendment"), "l": Owned(None, "law_change")}[i])
    u = login_client(server.app, "user", tmp_path, monkeypatch)
    assert u.get("/api/w05/items/l").status_code == 404
    assert u.post("/api/w05/items/l/approve").status_code == 404
    assert u.get("/api/w05/items/khong-co").json() == u.get("/api/w05/items/l").json()
    a = login_client(server.app, "admin", tmp_path, monkeypatch)
    assert a.post("/api/w05/items/a/approve").status_code == 403       # Admin chỉ xem phụ lục


def test_item_resolver_default_is_closed_for_user_when_no_w05_context(tmp_path, monkeypatch):
    """Bối cảnh W05 luôn có trên server thật (kho luật mở nó); chưa cấu hình thì User vẫn bị đóng cổng."""
    monkeypatch.setattr(w05_api.CONFIG, "context", None)
    u = login_client(server.app, "user", tmp_path, monkeypatch)
    assert u.get("/api/w05/items/bat-ky").status_code == 404
    a = login_client(server.app, "admin", tmp_path, monkeypatch)
    assert a.get("/api/w05/items/bat-ky").status_code != 401          # Admin đi qua cổng, W05 chưa cấu hình tự trả lỗi của nó


def test_public_routes_need_no_login(tmp_path, monkeypatch):
    c = anonymous_client(server.app, tmp_path, monkeypatch)
    r = c.get("/login")
    assert r.status_code == 200 and "/api/auth/login" in r.text
    assert c.get("/api/health").json() == {"status": "ok"}
    r = c.post("/api/auth/login", json={"username": "khong-co", "password": "mat-khau-sai-9"})
    assert r.status_code == 401 and r.json() == {"error": GENERIC}
    assert c.get("/contract-studio/assets/khong-co-file.js").status_code != 401
    assert c.get("/api/auth/me").status_code == 401


def test_logged_in_user_and_admin_can_logout_and_me(tmp_path, monkeypatch):
    for role in ("user", "admin"):
        c = login_client(server.app, role, tmp_path, monkeypatch)
        assert c.get("/api/auth/me").json() == {"username": USERNAMES[role], "role": role}
        assert c.post("/api/auth/logout").status_code == 200
        assert c.get("/api/auth/me").status_code == 401


def test_cors_preflight_unauthenticated_ok(tmp_path, monkeypatch):
    c = anonymous_client(server.app, tmp_path, monkeypatch)
    origin = "http://127.0.0.1:5173"
    for path in ("/api/chat", "/api/contracts", "/api/auth/login"):
        r = c.options(path, headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        assert r.status_code == 200, path
        assert r.headers["access-control-allow-origin"] == origin
        assert "POST" in r.headers["access-control-allow-methods"]


def test_cross_origin_post_blocked_on_server_app(tmp_path, monkeypatch):
    c = login_client(server.app, "user", tmp_path, monkeypatch)
    r = c.post("/api/chat", json={"query": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_ready_middleware_skipped_for_anonymous(tmp_path, monkeypatch, owners_fake):
    calls = []
    monkeypatch.setattr(w05_api, "ensure_ready", lambda: calls.append(1))
    c = anonymous_client(server.app, tmp_path, monkeypatch)
    assert c.get("/api/contracts").status_code == 401
    assert c.get("/api/rules/dossiers").status_code == 401
    assert calls == []
    u = login_client(server.app, "user", tmp_path, monkeypatch)
    assert u.get("/api/contracts/theirs").status_code == 404
    assert calls == [1]


def test_auth_is_configured_lazily_at_import():
    # server nạp được mà không dựng kho / khóa phiên / pipeline
    code = (
        "import sys; sys.path[:0] = [r'%s', r'%s']; import server, access; "
        "assert access._state['store'] is None and access._state['secret'] is None; "
        "assert server._pipeline is None" % (ROOT / "ui", ROOT / "src")
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0, r.stderr[-800:]


def test_startup_fails_fast_on_bad_auth_dir(tmp_path, monkeypatch):
    blocker = tmp_path / "la-mot-tep"
    blocker.write_text("x")
    monkeypatch.setattr(access, "_state", access._fresh_state())
    access.configure(auth_dir=lambda: blocker / "auth", env={})
    with pytest.raises(access.AccessSetupError):
        server.startup_check()


# ───────────────────────── trang đăng nhập: chỉ nhận ?next= cùng site ─────────────────────────

def _safe_next_js() -> str:
    text = (ROOT / "ui" / "login.html").read_text(encoding="utf-8")
    return text.split("// safeNext:begin", 1)[1].split("// safeNext:end", 1)[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="cần node để chạy đoạn JS của trang đăng nhập")
def test_login_page_accepts_only_same_site_next():
    cases = {
        "/upload": "/upload", "/review?a=1&b=2": "/review?a=1&b=2", "/": "/",
        "//evil.example": None, "https://evil.example/x": None, "http://evil.example": None,
        "/\\evil.example": None, "\\\\evil.example": None, "/ok\\x": None, "evil": None,
        "/\t/evil.example": None, "/\n/evil.example": None, "": None, None: None, "javascript:alert(1)": None, "/a/../b": "/a/../b",
    }
    import json
    script = _safe_next_js() + "\nconst cases = %s;\nconst out = cases.map(([k]) => safeNext(k));\nconsole.log(JSON.stringify(out));" % json.dumps(
        [[k] for k in cases]
    )
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == list(cases.values())


def test_login_page_posts_to_auth_api_and_routes_by_role():
    text = (ROOT / "ui" / "login.html").read_text(encoding="utf-8")
    assert "/api/auth/login" in text and "/admin" in text and 'type="password"' in text
