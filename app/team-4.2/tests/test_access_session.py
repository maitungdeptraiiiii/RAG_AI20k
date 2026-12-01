"""Đợt 1 Task 3: phiên đăng nhập ký, /api/auth/*, chặn Origin lạ, giới hạn đoán mật khẩu."""
import json
import sys
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
import access  # noqa: E402
from access import auth_routes, principal_of, session_middleware  # noqa: E402

PW = "mat-khau-gia-1"
PW2 = "mat-khau-gia-2"
GENERIC = "Sai tên đăng nhập hoặc mật khẩu"


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def build(tmp_path, extra_env=None, clock=None, base_url="http://localhost"):
    access.reset_for_tests()
    env = {
        "ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": PW,
        "DEMO_USER_USERNAME": "alice", "DEMO_USER_PASSWORD": PW2,
        **(extra_env or {}),
    }
    access.configure(auth_dir=lambda: tmp_path / "auth", env=env, clock=clock)

    async def echo(request):
        p = principal_of(request)
        return JSONResponse({"who": p.username if p else None})

    routes = auth_routes() + [Route("/echo", echo, methods=["GET", "POST"])]
    app = Starlette(routes=routes, middleware=session_middleware())
    return TestClient(app, base_url=base_url)


@pytest.fixture(autouse=True)
def _reset():
    yield
    access.reset_for_tests()


@pytest.fixture
def client(tmp_path):
    return build(tmp_path)


def login(c, user="alice", pw=PW2, **kw):
    return c.post("/api/auth/login", json={"username": user, "password": pw}, **kw)


def test_login_success_sets_signed_httponly_cookie(client):
    r = login(client)
    assert r.status_code == 200
    assert r.json() == {"username": "alice", "role": "user"}
    sc = r.headers["set-cookie"].lower()
    assert "rag_session=" in sc and "httponly" in sc and "samesite=lax" in sc and "max-age=43200" in sc
    assert "secure" not in sc
    assert PW2 not in r.headers["set-cookie"]
    assert client.get("/api/auth/me").json() == {"username": "alice", "role": "user"}


def test_cookie_secure_flag_follows_env(tmp_path):
    c = build(tmp_path, {"COOKIE_SECURE": "1"})
    assert "secure" in login(c).headers["set-cookie"].lower()


def test_login_wrong_password_401_generic_message(client):
    wrong_pw = login(client, "alice", "sai-mat-khau-9")
    unknown = login(client, "khong-co", PW2)
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json() == unknown.json() == {"error": GENERIC}
    assert "set-cookie" not in wrong_pw.headers


@pytest.mark.parametrize("body", [{}, {"username": "alice"}, {"username": 1, "password": 2}, []])
def test_login_malformed_body_is_400(client, body):
    assert client.post("/api/auth/login", json=body).status_code == 400
    assert client.post("/api/auth/login", content=b"khong phai json").status_code == 400


def test_me_requires_login(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and "error" in r.json()


def test_me_returns_role_looked_up_live(tmp_path):
    c = build(tmp_path)
    login(c)
    store = access._store()
    assert c.get("/api/auth/me").json()["role"] == "user"
    # đổi vai trò trực tiếp trong kho (không qua API) -> request kế tiếp thấy ngay
    import sqlite3
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE users SET role='admin' WHERE username='alice'")
    assert c.get("/api/auth/me").json() == {"username": "alice", "role": "admin"}
    store.set_disabled("alice", True)
    assert c.get("/api/auth/me").status_code == 401
    store.set_disabled("alice", False)
    assert c.get("/api/auth/me").status_code == 401  # cookie cũ không sống lại khi mở khóa


def test_deleted_user_cookie_is_401(tmp_path):
    c = build(tmp_path)
    login(c)
    import sqlite3
    with sqlite3.connect(access._store().path) as db:
        db.execute("DELETE FROM users WHERE username='alice'")
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/echo").json() == {"who": None}


def test_password_change_invalidates_session(tmp_path):
    c = build(tmp_path)
    login(c)
    access._store().set_password("alice", "mat-khau-moi-3")
    assert c.get("/api/auth/me").status_code == 401


def test_tampered_cookie_is_401_not_500(client):
    login(client)
    good = client.cookies.get("rag_session")
    for bad in (good[:-3] + "xyz", "rac", "", good + "A", "a.b.c"):
        r = client.get("/api/auth/me", headers={"cookie": f"rag_session={bad}"})
        assert r.status_code == 401, bad


def test_logout_invalidates_old_cookie(client):
    login(client)
    old = client.cookies.get("rag_session")
    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    # cookie cũ chép lại từ trước khi đăng xuất không dùng được
    r = client.get("/api/auth/me", headers={"cookie": f"rag_session={old}"})
    assert r.status_code == 401


def test_logout_without_session_is_ok(client):
    assert client.post("/api/auth/logout").status_code == 200


def test_login_rotates_session(client):
    login(client)
    first = client.cookies.get("rag_session")
    login(client)  # cùng giây, cùng tài khoản: vẫn phải ra cookie khác
    second = client.cookies.get("rag_session")
    assert first and second and first != second


def test_login_as_other_user_replaces_session(client):
    login(client, "alice", PW2)
    login(client, "admin", PW)
    assert client.get("/api/auth/me").json() == {"username": "admin", "role": "admin"}


def test_username_is_normalized_on_login(client):
    assert login(client, "  Alice ", PW2).json()["username"] == "alice"


def test_throttle_after_five_failures(tmp_path):
    clock = FakeClock()
    c = build(tmp_path, clock=clock)
    for _ in range(5):
        assert login(c, "alice", "sai-mat-khau-9").status_code == 401
    r = login(c, "alice", PW2)  # đúng mật khẩu nhưng đang bị khóa tạm
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1
    assert "error" in r.json()
    # tên viết hoa khác cũng cùng bộ đếm (chuẩn hóa)
    assert login(c, "ALICE", PW2).status_code == 429
    clock.t += 299
    assert login(c, "alice", PW2).status_code == 429
    clock.t += 2
    assert login(c, "alice", PW2).status_code == 200


def test_throttle_is_per_username_and_cleared_on_success(tmp_path):
    clock = FakeClock()
    c = build(tmp_path, clock=clock)
    for _ in range(4):
        login(c, "alice", "sai-mat-khau-9")
    assert login(c, "admin", PW).status_code == 200  # tên khác: bộ đếm riêng
    assert login(c, "alice", PW2).status_code == 200  # thành công xóa bộ đếm
    for _ in range(4):
        assert login(c, "alice", "sai-mat-khau-9").status_code == 401
    assert login(c, "alice", PW2).status_code == 200


def test_throttle_counter_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "_THROTTLE_MAX_KEYS", 20)  # scrypt mỗi lần thử: giữ test nhanh
    clock = FakeClock()
    c = build(tmp_path, clock=clock)
    for i in range(35):
        login(c, f"ke-la-{i}", "sai-mat-khau-9")
        assert len(access._state["throttle"]) <= 20
    assert len(access._state["throttle"]) == 20


def test_cross_origin_post_blocked(client):
    r = client.post("/echo", headers={"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json() == {"error": "Origin không hợp lệ"}
    r = login(client, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert client.post("/echo", headers={"Origin": "null"}).status_code == 403
    for m in ("put", "patch", "delete"):
        r = client.request(m, "/echo", headers={"Origin": "http://evil.example"})
        assert r.status_code == 403, m


def test_same_origin_and_missing_origin_post_allowed(client):
    assert client.post("/echo").status_code == 200
    assert client.post("/echo", headers={"Origin": "http://localhost"}).status_code == 200
    assert login(client, headers={"Origin": "http://localhost"}).status_code == 200


def test_cors_dev_origin_allowed(client):
    assert client.post("/echo", headers={"Origin": "http://127.0.0.1:5173"}).status_code == 200
    assert client.post("/echo", headers={"Origin": "http://localhost:5173"}).status_code == 200
    assert client.post("/echo", headers={"Origin": "http://127.0.0.1:9999"}).status_code == 403


def test_cors_origins_env_overrides_default(tmp_path):
    c = build(tmp_path, {"CORS_ORIGINS": "https://app.example, https://b.example"})
    assert c.post("/echo", headers={"Origin": "https://app.example"}).status_code == 200
    assert c.post("/echo", headers={"Origin": "http://127.0.0.1:5173"}).status_code == 403


def test_get_never_blocked_by_origin(client):
    assert client.get("/echo", headers={"Origin": "http://evil.example"}).status_code == 200
    assert client.head("/api/health", headers={"Origin": "http://evil.example"}).status_code != 403


def test_options_preflight_not_blocked(client):
    r = client.options("/echo", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert r.status_code != 403


def test_allowed_hosts_enforced_only_when_configured(tmp_path):
    c = build(tmp_path, base_url="http://khac.example")
    assert c.get("/api/health").status_code == 200  # không đặt ALLOWED_HOSTS: không kiểm Host
    c = build(tmp_path, {"ALLOWED_HOSTS": "localhost, ung-dung.local"}, base_url="http://khac.example")
    r = c.get("/api/health")
    assert r.status_code == 400 and "error" in r.json()
    c = build(tmp_path, {"ALLOWED_HOSTS": "localhost, ung-dung.local"}, base_url="http://localhost")
    assert c.get("/api/health").status_code == 200
    c = build(tmp_path, {"ALLOWED_HOSTS": "localhost"}, base_url="http://localhost:8501")
    assert c.get("/api/health").status_code == 200  # bỏ cổng khi so


def test_session_secret_persisted_between_restarts(tmp_path):
    c1 = build(tmp_path)
    login(c1)
    cookie = c1.cookies.get("rag_session")
    key = tmp_path / "auth" / "session.key"
    assert key.is_file() and len(key.read_bytes()) == 32
    key_bytes = key.read_bytes()
    # khởi động lại (cùng thư mục, không SESSION_SECRET): cookie vẫn hợp lệ
    c2 = build(tmp_path)
    assert c2.get("/api/auth/me", headers={"cookie": f"rag_session={cookie}"}).status_code == 200
    # đặt SESSION_SECRET: cookie cũ vô hiệu
    c3 = build(tmp_path, {"SESSION_SECRET": "bi-mat-khac-cho-test-0123456789ab"})
    assert c3.get("/api/auth/me", headers={"cookie": f"rag_session={cookie}"}).status_code == 401
    assert key.read_bytes() == key_bytes  # file khóa không bị ghi đè


def test_session_secret_env_does_not_create_key_file(tmp_path):
    c = build(tmp_path, {"SESSION_SECRET": "bi-mat-cho-test-0123456789abcdef"})
    login(c)
    assert not (tmp_path / "auth" / "session.key").exists()


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_bootstrap_users_created_on_first_use(tmp_path):
    c = build(tmp_path)
    assert [p.username for p in access._store().list()] == ["admin", "alice"]
    assert login(c, "admin", PW).json()["role"] == "admin"


def test_unusable_auth_dir_gives_clear_vietnamese_error(tmp_path):
    bad = tmp_path / "la-mot-tep"
    bad.write_text("x")
    access.reset_for_tests()
    access.configure(auth_dir=lambda: bad / "auth", env={"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": PW})
    with pytest.raises(access.AccessSetupError) as ei:
        access._store()
    assert str(bad) in str(ei.value) and PW not in str(ei.value)
    app = Starlette(routes=auth_routes(), middleware=session_middleware())
    c = TestClient(app, base_url="http://localhost")
    r = login(c, "admin", PW)
    assert r.status_code == 503 and "error" in r.json() and PW not in r.text
    assert c.get("/api/health").status_code == 503  # không phục vụ khi cấu hình hỏng: kiểm tra sức khỏe thấy ngay


def test_unconfigured_is_a_clear_error():
    access.reset_for_tests()
    with pytest.raises(access.AccessSetupError):
        access._store()


def test_require_principal_raises_unauthorized():
    class Req:
        scope = {}

    with pytest.raises(access.Unauthorized):
        access.require_principal(Req())
    assert principal_of(Req()) is None
    Req.scope = {"principal": access.Principal("alice", "user")}
    assert access.require_principal(Req()).username == "alice"


@pytest.mark.parametrize("user,pw", [("\ud800ab", PW), ("admin", "mat\udc00khau-gia-1")])
def test_login_with_lone_surrogate_is_not_500(client, user, pw):
    raw = json.dumps({"username": user, "password": pw})  # ensure_ascii: gửi dạng \ud800 hợp lệ trên đường truyền
    r = client.post("/api/auth/login", content=raw, headers={"content-type": "application/json"})
    assert r.status_code in (400, 401)
    if r.status_code == 401:
        assert r.json()["error"] == GENERIC


def test_short_session_secret_is_refused_without_echo(tmp_path):
    secret = "ngan-hon-32-ky-tu"
    build(tmp_path, {"SESSION_SECRET": secret})
    with pytest.raises(access.AccessSetupError) as ei:
        access.ensure_ready()
    assert "SESSION_SECRET" in str(ei.value) and secret not in str(ei.value)
    c = build(tmp_path, {"SESSION_SECRET": secret})
    r = login(c, "admin", PW)
    assert r.status_code == 503 and secret not in r.text
