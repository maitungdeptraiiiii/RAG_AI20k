"""Trợ giúp test: dựng tài khoản giả, đăng nhập qua /api/auth/login, trả client đã mang cookie phiên.

Mật khẩu ở đây chỉ dùng cho test (thư mục tạm); không phải mật khẩu thật của hệ thống.
"""

from __future__ import annotations

import sys
from pathlib import Path

from starlette.testclient import TestClient

_UI = Path(__file__).resolve().parents[1] / "ui"
if str(_UI) not in sys.path:
    sys.path.insert(0, str(_UI))

import access  # noqa: E402

TEST_PASSWORD = "mat-khau-gia-cho-test-1"
USERNAMES = {"admin": "quan-tri", "user": "nguoi-dung"}
_ENV_TO_CLEAR = (
    "ADMIN_USERNAME", "ADMIN_PASSWORD", "DEMO_USER_USERNAME", "DEMO_USER_PASSWORD",
    "SESSION_SECRET", "COOKIE_SECURE", "ALLOWED_HOSTS",
)


def prepare_auth(tmp_path, monkeypatch) -> Path:
    """Đặt AUTH_DIR vào thư mục tạm, tạo hai tài khoản giả (admin, user), đặt lại trạng thái `access`.

    Trạng thái `access` được thay bằng bản mới qua monkeypatch nên cuối test tự trở về như cũ."""
    auth_dir = Path(tmp_path) / "auth"
    monkeypatch.setenv("AUTH_DIR", str(auth_dir))
    for key in _ENV_TO_CLEAR:
        monkeypatch.delenv(key, raising=False)
    store = access.UserStore(auth_dir / "users.sqlite")
    for role, name in USERNAMES.items():
        if not store.exists(name):
            store.create(name, TEST_PASSWORD, role)
    monkeypatch.setattr(access, "_state", access._fresh_state())
    access.reset_for_tests()
    access.configure(auth_dir=lambda: auth_dir)
    return auth_dir


def anonymous_client(app, tmp_path, monkeypatch, **kwargs) -> TestClient:
    """Client chưa đăng nhập, nhưng kho tài khoản đã trỏ vào thư mục tạm."""
    prepare_auth(tmp_path, monkeypatch)
    return TestClient(app, base_url=kwargs.pop("base_url", "http://localhost"), **kwargs)


def login_client(app, role, tmp_path, monkeypatch, **kwargs) -> TestClient:
    """Client đã đăng nhập với vai `role` ("admin" hoặc "user"); cookie nằm trong client."""
    client = anonymous_client(app, tmp_path, monkeypatch, **kwargs)
    r = client.post("/api/auth/login", json={"username": USERNAMES[role], "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    return client


def login_cookies(app, role, tmp_path, monkeypatch) -> dict[str, str]:
    """Cookie phiên cho các test dùng httpx.AsyncClient / ASGITransport."""
    client = login_client(app, role, tmp_path, monkeypatch)
    return dict(client.cookies)


class AsPrincipal:
    """ASGI nhỏ đặt `scope["principal"]` cho test module riêng lẻ (dựng `Starlette(routes=module.routes)`, không qua
    `server.app`): handler đã đọc người đăng nhập từ scope nên cần có sẵn. Không dùng để thay phép kiểm của `secure()`."""

    def __init__(self, app, username: str = "nguoi-dung", role: str = "user") -> None:
        self.app, self.principal = app, access.Principal(username, role)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "principal": self.principal}
        await self.app(scope, receive, send)


def login_named(app, username: str, password: str = TEST_PASSWORD, **kwargs) -> TestClient:
    """Client mới đăng nhập bằng tài khoản có tên (đã tạo trong kho tài khoản của test); mỗi client một cookie riêng."""
    client = TestClient(app, base_url=kwargs.pop("base_url", "http://localhost"), **kwargs)
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return client
