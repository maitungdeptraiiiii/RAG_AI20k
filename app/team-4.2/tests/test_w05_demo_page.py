"""Trang /thay-doi-luat (trình bày demo W05): route, mục menu trang chính, Docker có entry."""
import re
import sys
from pathlib import Path

from tests.auth_helpers import login_client

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "ui"))


def test_demo_page_route_serves_entry_or_503(tmp_path, monkeypatch):
    import server
    client = login_client(server.app, "admin", tmp_path, monkeypatch)
    r = client.get("/thay-doi-luat")
    assert r.status_code in (200, 503)
    if r.status_code == 200:
        assert "Thay đổi luật" in re.search(r"<title>(.*?)</title>", r.text)[1]
        assert "/contract-studio/assets/" in r.text


def test_main_sidebar_links_demo_page():
    html = (APP / "ui" / "index.html").read_text(encoding="utf-8")
    assert "location.href='/thay-doi-luat'" in html
    assert re.search(r"location.href='/thay-doi-luat'.*?<span>Thay đổi luật</span>", html, re.S)


def test_docker_ships_demo_entry():
    assert "contract-studio/thay-doi-luat.html" in (APP / "docker" / "Dockerfile").read_text(encoding="utf-8")
    assert "!contract-studio/thay-doi-luat.html" in (APP / ".dockerignore").read_text(encoding="utf-8").splitlines()


def test_demo_page_built(tmp_path, monkeypatch):
    """Sau `npm run build`: dist có entry riêng, route trả 200 và tải được JS của trang."""
    import server
    assert (APP / "contract-studio" / "dist" / "thay-doi-luat.html").is_file()
    client = login_client(server.app, "admin", tmp_path, monkeypatch)
    r = client.get("/thay-doi-luat")
    assert r.status_code == 200
    src = re.search(r'src="([^"]+\.js)"', r.text)[1]
    assert src.startswith("/contract-studio/assets/") and client.get(src).status_code == 200
