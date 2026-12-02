"""ui/server.py — xem tài liệu: tên file tiếng Việt (header Latin-1) và chặn path traversal."""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from tests.auth_helpers import login_client

UI = Path(__file__).resolve().parents[1] / "ui" / "server.py"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("team42_server", UI)
    server = importlib.util.module_from_spec(spec)
    sys.modules["team42_server"] = server
    spec.loader.exec_module(server)

    data = tmp_path / "data"
    (data / "raw").mkdir(parents=True)
    (data / "cache" / "ocr").mkdir(parents=True)
    (data / "raw" / "Luật tiếp cận thông tin_0001.pdf").write_bytes(b"%PDF-1.4 fake")
    (data / "raw" / "luat.txt").write_text("Điều 1. Nội dung", encoding="utf-8")
    (data / "cache" / "ocr" / "abc.txt").write_text("text OCR gốc chưa mask: 0912345678", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("OPENROUTER_API_KEY=sk-secret", encoding="utf-8")

    import fitz

    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "scan")
    pdf.save(data / "raw" / "scan.pdf")
    (data / "extracted").mkdir()
    (data / "extracted" / "d1.json").write_text(json.dumps({"doc_id": "d1", "source": "scan.pdf", "pages": [
        {"index": 0, "page": 1, "kind": "ocr", "text": "Điều 1. <b>Phạm vi</b> [PHONE_1]"}]}), encoding="utf-8")
    (data / "ingest_reports").mkdir()
    (data / "ingest_reports" / "d1.json").write_text(json.dumps({"doc_id": "d1", "source": "scan.pdf", "pages_detail": [
        {"index": 0, "kind": "ocr", "confidence": 43.4, "confidence_status": "low", "ocr_reason": "empty",
         "issues": [{"code": "ocr.low_confidence", "detail": "Độ tin cậy OCR thấp"}]}]}), encoding="utf-8")
    old_chunks = [SimpleNamespace(source="cu.txt", page_start=None, text="Điều 9. Đoạn cũ")]

    settings = SimpleNamespace(data_dir=data)
    pipeline = SimpleNamespace(store=SimpleNamespace(
        all=lambda: [], by_doc=lambda doc_id: old_chunks if doc_id == "old" else []))
    monkeypatch.setattr(server, "get_pipeline", lambda: (pipeline, settings))
    monkeypatch.chdir(tmp_path)                     # Path("data/team-4.2") không tồn tại trong tmp
    return login_client(server.app, "admin", tmp_path, monkeypatch)    # trang nạp / duyệt / trích xuất chỉ cho Admin


@pytest.fixture()
def user_client(client, tmp_path, monkeypatch):
    """Cùng ứng dụng, đăng nhập vai User (các trang hợp đồng chỉ mở cho User)."""
    return login_client(client.app, "user", tmp_path, monkeypatch)


def test_pdf_with_vietnamese_name_is_served(client):
    r = client.get("/doc/" + quote("Luật tiếp cận thông tin_0001.pdf"))
    assert r.status_code == 200 and r.content == b"%PDF-1.4 fake"
    cd = r.headers["content-disposition"]
    assert cd.startswith('inline; filename="Luat tiep can thong tin_0001.pdf"')
    assert "filename*=UTF-8''Lu%E1%BA%ADt%20ti%E1%BA%BFp" in cd


@pytest.mark.parametrize("name", [
    "../secret.txt", "..%2Fsecret.txt", "..%5Csecret.txt", "raw/../../secret.txt", "*.txt", "abc.txt",
])
def test_traversal_glob_and_private_dirs_are_blocked(client, name):
    for route in ("/doc/", "/api/doc_content/"):
        r = client.get(route + name)
        assert "sk-secret" not in r.text and "0912345678" not in r.text, (route, name)


def test_normal_text_doc_still_works(client):
    r = client.get("/api/doc_content/luat.txt")
    assert r.status_code == 200 and r.json()["content"] == "Điều 1. Nội dung"


def test_doc_only_serves_files_in_raw_not_contracts_or_legal_uploads(client, tmp_path):
    # hợp đồng đã lưu và bản gốc luật admin tải lên đều tên original.* — KHÔNG được phục vụ qua /doc
    # (vừa ở data_dir, vừa ở Path("data/team-4.2") mà rglob từng quét)
    for base in (tmp_path / "data", tmp_path / "data" / "team-4.2"):
        (base / "contracts" / "c-abc").mkdir(parents=True)
        (base / "contracts" / "c-abc" / "original.pdf").write_bytes(b"%PDF-1.4 hop dong rieng")
        (base / "legal" / "uploads" / "u1").mkdir(parents=True)
        (base / "legal" / "uploads" / "u1" / "original.txt").write_text("luat rieng", encoding="utf-8")
    for route, name in (("/doc/", "original.pdf"), ("/doc/", "original.txt"),
                        ("/api/doc_content/", "original.txt"), ("/api/doc_content/", "original.pdf")):
        r = client.get(route + name)
        assert "hop dong rieng" not in r.text and "luat rieng" not in r.text, (route, name)
        assert r.content != b"%PDF-1.4 hop dong rieng", (route, name)
        if route == "/doc/":
            assert r.status_code == 404, (route, name)
        else:                                   # doc_content trả JSON rỗng khi không có file nguồn
            assert r.json()["content"] == "", (route, name)


def test_doc_does_not_serve_file_outside_raw(client, tmp_path):
    (tmp_path / "data" / "luat-o-goc.txt").write_text("luat ngoai raw", encoding="utf-8")
    (tmp_path / "data" / "team-4.2").mkdir()
    (tmp_path / "data" / "team-4.2" / "luat-o-goc2.txt").write_text("luat ngoai raw 2", encoding="utf-8")
    for name in ("luat-o-goc.txt", "luat-o-goc2.txt"):
        r = client.get("/api/doc_content/" + name)
        assert r.json()["content"] == "" and "luat ngoai raw" not in r.text, name
        assert client.get("/doc/" + name).status_code == 404, name


def test_doc_serves_file_from_cwd_raw_fallback(client, tmp_path):
    (tmp_path / "data" / "team-4.2" / "raw").mkdir(parents=True)
    (tmp_path / "data" / "team-4.2" / "raw" / "luat-cu.txt").write_text("Điều 2. Cũ", encoding="utf-8")
    r = client.get("/api/doc_content/luat-cu.txt")
    assert r.status_code == 200 and r.json()["content"] == "Điều 2. Cũ"


def test_extracted_view_shows_full_text_with_page_image_and_review_badges(client):
    r = client.get("/extracted/d1")
    assert r.status_code == 200
    assert "Điều 1. &lt;b&gt;Phạm vi&lt;/b&gt; [PHONE_1]" in r.text          # escape HTML, giữ placeholder PII
    assert "Tin cậy 43.4" in r.text and "Độ tin cậy OCR thấp" in r.text and 'class="card review"' in r.text
    assert "/api/page_image/d1/1" in r.text
    img = client.get("/api/page_image/d1/1")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png" and img.content[1:4] == b"PNG"
    assert client.get("/api/page_image/d1/9").status_code == 404


def test_extracted_view_falls_back_to_chunks_for_old_documents(client):
    r = client.get("/extracted/old")
    assert r.status_code == 200 and "Điều 9. Đoạn cũ" in r.text and "dựng lại từ" in r.text
    assert client.get("/extracted/khong-co").status_code == 404


def test_upload_page_has_legal_mode(client):
    r = client.get("/upload")
    assert r.status_code == 200
    assert 'id="mode-legal"' in r.text and 'id="legal-steps"' in r.text and 'id="mode-normal"' in r.text
    js = client.get("/upload_legal.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    assert "/api/legal/uploads" in js.text and "/api/legal/jobs/" in js.text


def test_review_page_polls_jobs(client):
    r = client.get("/review")
    assert r.status_code == 200
    assert "/api/legal/jobs/" in r.text and "Đang áp dụng quyết định…" in r.text and "document" in r.text


def test_chat_page_has_contract_hooks_and_script(client, user_client):
    page = user_client.get("/").text
    assert 'id="contract-mode-bar"' in page and "/contracts.js" in page and "ContractUI.openPlusMenu" in page
    js = client.get("/contracts.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    body = js.text
    for needle in ("/api/contracts", "Hỏi tự do", "Hỏi với hợp đồng", "Đính kèm hợp đồng để soát",
                   "Hỏi về hợp đồng này", "hết phiên"):
        assert needle in body, needle
    assert "/run" not in body and "/reports/" not in body                    # luồng soát cũ đã gỡ


def test_old_contracts_page_redirects_to_studio(user_client):
    client = user_client
    r = client.get("/contracts", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/contract-studio/"
    r = client.get("/contracts?cid=abc%20d", follow_redirects=False)
    assert r.headers["location"] == "/contract-studio/?contract=abc%20d"              # id cũ mở được trong Studio
    assert client.get("/contract_page.js").status_code == 404                           # trang cũ đã gỡ


def test_contract_ask_page_served(user_client):
    client = user_client
    r = client.get("/contracts/ask")
    assert r.status_code == 200 and "contract_ask.js" in r.text and "contract_qa.js" in r.text
    for path in ("/contract_ask.js", "/contract_qa.js"):
        js = client.get(path)
        assert js.status_code == 200 and "javascript" in js.headers["content-type"], path
