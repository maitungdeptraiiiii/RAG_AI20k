"""ui/server.py — cứng hoá: tắt debug, CORS chỉ nguồn dev đã khai báo, lỗi không lộ traceback."""

import importlib.util
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from tests.auth_helpers import login_client

UI = Path(__file__).resolve().parents[1] / "ui" / "server.py"
EVIL = "http://evil.example"
VITE = "http://localhost:5173"


def _load(tmp_path, monkeypatch, cors: str | None = None):
    """Nạp server.py sau khi đặt env (CORS_ORIGINS đọc lúc nạp module)."""
    if cors is None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("CORS_ORIGINS", cors)
    monkeypatch.chdir(tmp_path)
    spec = importlib.util.spec_from_file_location("team42_server_hardening", UI)
    server = importlib.util.module_from_spec(spec)
    sys.modules["team42_server_hardening"] = server
    spec.loader.exec_module(server)
    return server


def _preflight(server, origin: str):
    with TestClient(server.app) as c:
        return c.options("/api/info", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})


def test_debug_is_off(tmp_path, monkeypatch):
    assert _load(tmp_path, monkeypatch).app.debug is False


def test_unlisted_origin_is_not_allowed(tmp_path, monkeypatch):
    r = _preflight(_load(tmp_path, monkeypatch), EVIL)
    allow = r.headers.get("access-control-allow-origin")
    assert allow != "*" and allow != EVIL


def test_default_dev_origin_is_allowed(tmp_path, monkeypatch):
    r = _preflight(_load(tmp_path, monkeypatch), VITE)
    assert r.headers.get("access-control-allow-origin") == VITE


def test_default_allows_127_dev_origin(tmp_path, monkeypatch):
    r = _preflight(_load(tmp_path, monkeypatch), "http://127.0.0.1:5173")
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


def test_env_overrides_allow_list(tmp_path, monkeypatch):
    server = _load(tmp_path, monkeypatch, cors="http://a.test")
    assert _preflight(server, "http://a.test").headers.get("access-control-allow-origin") == "http://a.test"
    assert _preflight(server, VITE).headers.get("access-control-allow-origin") is None


def test_env_list_is_comma_separated_and_trimmed(tmp_path, monkeypatch):
    server = _load(tmp_path, monkeypatch, cors="http://a.test, http://b.test")
    assert _preflight(server, "http://b.test").headers.get("access-control-allow-origin") == "http://b.test"


def test_methods_and_headers_are_narrowed(tmp_path, monkeypatch):
    r = _preflight(_load(tmp_path, monkeypatch), VITE)
    assert set(m.strip() for m in r.headers["access-control-allow-methods"].split(",")) == {"GET", "POST", "DELETE", "OPTIONS"}
    headers = {h.strip() for h in r.headers["access-control-allow-headers"].split(",")}
    assert "Content-Type" in headers and "*" not in headers   # Starlette tự thêm các header CORS-safelisted


def test_unhandled_error_does_not_leak_traceback(tmp_path, monkeypatch):
    server = _load(tmp_path, monkeypatch)

    def boom():
        raise RuntimeError("bí mật nội bộ")

    monkeypatch.setattr(server, "get_pipeline", boom)
    c = login_client(server.app, "user", tmp_path, monkeypatch, raise_server_exceptions=False)
    r = c.get("/api/info")
    assert r.status_code == 500
    assert "Traceback" not in r.text and "bí mật nội bộ" not in r.text
