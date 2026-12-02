"""API chế độ trình diễn: tắt -> báo chưa bật; bật -> chạy demo chuyển sang bản "sau", đặt lại về bản "trước"."""
import sys
from pathlib import Path

from starlette.applications import Starlette
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
import w05_api  # noqa: E402
from tests.auth_helpers import AsPrincipal  # noqa: E402


def _admin():
    return TestClient(AsPrincipal(Starlette(routes=w05_api.routes), "tung", "admin"))


def test_demo_off_reports_disabled_and_play_is_404(monkeypatch):
    monkeypatch.setattr(w05_api.CONFIG, "present_status", None)
    monkeypatch.setattr(w05_api.CONFIG, "present_switch", None)
    c = _admin()
    assert c.get("/api/w05/demo").json() == {"enabled": False}
    assert c.post("/api/w05/demo/play").status_code == 404


def test_play_and_reset_switch_state(monkeypatch):
    calls = []
    monkeypatch.setattr(w05_api.CONFIG, "present_status", lambda: {"enabled": True, "state": "before"})
    monkeypatch.setattr(w05_api.CONFIG, "present_switch", lambda which: calls.append(which) or {"state": which})
    c = _admin()
    assert c.post("/api/w05/demo/play").json() == {"state": "after"}
    assert c.post("/api/w05/demo/reset").json() == {"state": "before"}
    assert calls == ["after", "before"]


def test_demo_rollback_requires_reason_and_passes_actor(monkeypatch):
    calls = []
    monkeypatch.setattr(w05_api.CONFIG, "present_rollback", lambda reason, actor: calls.append((reason, actor)) or {"state": "rolledback"})
    c = _admin()
    assert c.post("/api/w05/demo/rollback", json={"reason": "  "}).status_code == 400
    assert c.post("/api/w05/demo/rollback", json={"reason": "diễn tập"}).json() == {"state": "rolledback"}
    assert calls == [("diễn tập", "tung")]


def test_demo_rollback_off_is_404(monkeypatch):
    monkeypatch.setattr(w05_api.CONFIG, "present_rollback", None)
    assert _admin().post("/api/w05/demo/rollback", json={"reason": "x"}).status_code == 404
