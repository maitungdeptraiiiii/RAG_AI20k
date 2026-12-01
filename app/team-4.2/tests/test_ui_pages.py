"""Giao diện tách User / Admin: kiểm HTML tĩnh phục vụ qua server.app (nút Admin nằm trong phần tử data-role="admin",
trang đăng nhập / quản trị, chuyển hướng theo vai trò). JS chạy ở trình duyệt nên ở đây chỉ kiểm nội dung HTML / JS tĩnh."""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from tests.auth_helpers import anonymous_client, login_client

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "ui"))

ADMIN_PAGES = ("/upload", "/review", "/thay-doi-luat")


class _Scan(HTMLParser):
    """Gom, cho từng phần tử có `href` / `onclick` trỏ tới trang Admin, xem nó (hoặc tổ tiên) có cờ data-role="admin" không."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[bool] = []
        self.links: list[tuple[str, bool]] = []
        self.admin_elements = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        gated = a.get("data-role") == "admin"
        self.admin_elements += gated
        void = tag in ("br", "img", "input", "meta", "link", "hr", "path", "line", "rect")
        inside = gated or (bool(self.stack) and self.stack[-1])
        for key in ("href", "onclick"):
            value = a.get(key) or ""
            if any(page in value for page in ADMIN_PAGES):
                self.links.append((value, inside))
        if not void:
            self.stack.append(inside)

    def handle_endtag(self, tag):
        if self.stack and tag not in ("br", "img", "input", "meta", "link", "hr", "path", "line", "rect"):
            self.stack.pop()


def _scan(html: str) -> _Scan:
    s = _Scan()
    s.feed(html)
    return s


def test_login_page_is_public(tmp_path, monkeypatch):
    import server
    client = anonymous_client(server.app, tmp_path, monkeypatch)
    r = client.get("/login")
    assert r.status_code == 200
    assert "/api/auth/login" in r.text


def test_chat_page_gates_admin_nav_behind_data_role(tmp_path, monkeypatch):
    import server
    client = login_client(server.app, "user", tmp_path, monkeypatch)
    r = client.get("/")
    assert r.status_code == 200
    scan = _scan(r.text)
    pages = {p for value, _ in scan.links for p in ADMIN_PAGES if p in value}
    assert pages == set(ADMIN_PAGES)                       # ba nút vẫn có trong HTML ...
    assert all(gated for _, gated in scan.links)           # ... nhưng đều nằm trong phần tử data-role="admin"
    assert re.search(r'data-role="admin"[^>]*\bhidden\b|\bhidden\b[^>]*data-role="admin"', r.text)  # mặc định ẩn
    assert "/api/auth/me" in r.text and "/api/auth/logout" in r.text


def test_chat_page_has_user_only_studio_button_and_no_admin_script_for_user(tmp_path, monkeypatch):
    import server
    html = login_client(server.app, "user", tmp_path, monkeypatch).get("/").text
    assert 'data-role="user"' in html
    assert "/contract-studio/" in html
    # contract_qa.js chỉ mở cho User: trang không được nạp cứng bằng thẻ <script src> (Admin sẽ nhận 403)
    assert not re.search(r'<script[^>]+src="/contract_qa\.js"', html)


def test_chat_page_ingest_and_docs_toggle_are_admin_only(tmp_path, monkeypatch):
    import server
    html = login_client(server.app, "admin", tmp_path, monkeypatch).get("/").text
    assert re.search(r'<div id="ingest-modal"[^>]*data-role="admin"', html)
    assert "/api/admin/docs/" in html and "user-visible" in html and "Dùng cho User" in html


def test_admin_page_links_three_pages(tmp_path, monkeypatch):
    import server
    r = login_client(server.app, "admin", tmp_path, monkeypatch).get("/admin")
    assert r.status_code == 200
    for page in ADMIN_PAGES:
        assert f'href="{page}"' in r.text
    assert "/api/auth/logout" in r.text


def test_admin_pages_for_user_redirect_home(tmp_path, monkeypatch):
    import server
    client = login_client(server.app, "user", tmp_path, monkeypatch)
    for page in ("/upload", "/review", "/admin"):
        r = client.get(page, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/", page


def test_pages_show_user_chip_and_logout(tmp_path, monkeypatch):
    import server
    admin = login_client(server.app, "admin", tmp_path, monkeypatch)
    for page in ("/upload", "/review", "/admin"):
        html = admin.get(page).text
        assert 'id="who"' in html and 'id="logout"' in html, page
        assert "/api/auth/logout" in html and "/login?next=" in html, page
    user = login_client(server.app, "user", tmp_path, monkeypatch)
    html = user.get("/contracts/ask").text
    assert 'id="who"' in html and 'id="logout"' in html and "/login?next=" in html


def test_contract_scripts_always_call_list_endpoint_without_stored_ids():
    ui = APP / "ui"
    for name in ("contracts.js", "contract_ask.js"):
        js = (ui / name).read_text(encoding="utf-8")
        assert "?ids=" not in js, name
        assert "justice_saved_contracts_v1" not in js and "ctpage.saved" not in js, name


def test_contract_qa_script_is_open_to_both_roles_but_not_anonymous(tmp_path, monkeypatch):
    import server
    for role in ("admin", "user"):
        r = login_client(server.app, role, tmp_path, monkeypatch).get("/contract_qa.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"], role
    anon = anonymous_client(server.app, tmp_path, monkeypatch)
    assert anon.get("/contract_qa.js", follow_redirects=False).status_code in (401, 302)


def test_chat_page_loads_contract_qa_for_every_role_and_wires_logout_first():
    html = (APP / "ui" / "index.html").read_text(encoding="utf-8")
    assert "loadScript('/contract_qa.js')" in html and "isAdmin()) await loadScript('/contract_qa.js')" not in html
    body = html[html.index("async function initAuth()"):]
    assert body.index("getElementById('logout')") < body.index("fetch('/api/auth/me')")   # đăng xuất nối trước khi gọi /me
    assert "auth-error" in html                                                          # có chỗ báo lỗi khi /me hỏng


def test_ui_fetch_helpers_redirect_to_login_on_401():
    """Phiên hết hạn giữa chừng: mọi hàm gọi /api trong trang chat và Contract hỏi đáp chuyển về /login?next=..."""
    redirect = "location.assign('/login?next=' + encodeURIComponent(location.pathname + location.search))"
    for name in ("index.html", "contracts.js", "contract_ask.js", "contract_qa.js"):
        text = (APP / "ui" / name).read_text(encoding="utf-8")
        assert redirect in text, name
        assert "401" in text, name
    index = (APP / "ui" / "index.html").read_text(encoding="utf-8")
    assert index.count("redirectIf401(") >= 5          # định nghĩa + /api/info, /api/chat, doc_content, /api/ingest
