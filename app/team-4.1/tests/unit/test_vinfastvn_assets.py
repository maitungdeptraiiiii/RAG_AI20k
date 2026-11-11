import hashlib
import io
import json
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

import pytest

from scripts.scape import vinfastvn


@pytest.fixture
def robots():
    rules = RobotFileParser()
    rules.parse(["User-agent: *", "Allow: /"])
    return rules


def test_colors_keep_codes_hex_surcharge_swatches_and_matching_car_images():
    html = """
    <div class="custom-mau-xe-gallery">
      <div><img src="/white.webp" alt="Trắng"><img src="/blue.webp" alt="Xanh"></div>
    </div>
    <div class="mau-xe-group mau-xe-group-basic">
      <div class="mau-xe-title">MÀU CƠ BẢN</div>
      <button class="mau-xe-button" data-index="0" data-color-code="CE18"
              style="background-color: #ffffff" title="Trắng"></button>
    </div>
    <div class="mau-xe-group mau-xe-group-advanced">
      <div class="mau-xe-title">MÀU NÂNG CAO + 8.000.000 VNĐ</div>
      <button class="mau-xe-button" data-index="1"
              data-advanced-color="/blue-swatch.webp" title="Xanh"></button>
    </div>
    <h2>Tổng Quan</h2><p>Mẫu xe được giới thiệu ở đây.</p>
    """
    page = vinfastvn.parse_page(f"{vinfastvn.SITE}/vinfast-vf-3/", html.encode())
    white, blue = page["colors"]
    assert white["hex"] == "#ffffff"
    assert white["code"] == "CE18"
    assert white["image_uri"] == f"{vinfastvn.SITE}/white.webp"
    assert blue["code"] is None  # Không đoán mã sơn từ tên file hoặc màu hiển thị.
    assert blue["group_label"] == "MÀU NÂNG CAO + 8.000.000 VNĐ"
    assert blue["image_uri"] == f"{vinfastvn.SITE}/blue.webp"
    assert blue["swatch_uri"] == f"{vinfastvn.SITE}/blue-swatch.webp"
    markdown = vinfastvn.to_markdown(page)
    assert "CE18" in markdown and "#ffffff" in markdown and "8.000.000 VNĐ" in markdown


def test_all_sections_keep_images_and_tables_with_original_merged_cells():
    html = """
    <div class="the-content-box" id="ngoai_that"><h2>Ngoại Thất</h2>
      <a href="/exterior-original.jpg"><img src="/thumbnail.jpg" alt="Ngoại thất"></a>
      <table><tr><th colspan="2">Trang bị</th></tr>
        <tr><td>Đèn</td><td>LED</td></tr></table>
    </div>
    <div class="the-content-box" id="noi_that"><h2>Nội Thất</h2>
      <img data-src="/lazy.jpg" src="data:image/gif;base64,AA=="
           srcset="/small.jpg 300w, /large.jpg 2000w">
    </div>
    <div class="the-content-box" id="thong_so"><h2>Thông Số</h2>
      <img src="/specs.png">
    </div>
    <nav><img src="/navigation.jpg"></nav><footer><img src="/footer.jpg"></footer>
    """
    page = vinfastvn.parse_page(f"{vinfastvn.SITE}/vinfast-vf-3/", html.encode())
    assert page["sections"]["ngoai_that"]["images"] == [f"{vinfastvn.SITE}/exterior-original.jpg"]
    assert page["sections"]["noi_that"]["images"] == [f"{vinfastvn.SITE}/large.jpg"]
    assert page["sections"]["ngoai_that"]["tables"][0] == [["Trang bị", "Trang bị"], ["Đèn", "LED"]]
    assert 'colspan="2"' in page["tables_html"][0]["html"]
    assert page["tables_html"][0]["section"] == "ngoai_that"
    markdown = vinfastvn.to_markdown(page)
    for name in ["exterior-original.jpg", "large.jpg", "specs.png"]:
        assert name in markdown
    for name in ["navigation.jpg", "footer.jpg", "data:image"]:
        assert name not in markdown


def test_promotion_images_and_tables_are_preserved():
    html = """
    <div class="product-khuyen-mai-container">
      <p>Ưu đãi tháng này</p><img src="/promotion.jpg">
      <table><tr><th>Phiên bản</th><th>Ưu đãi</th></tr>
        <tr><td>Eco</td><td>Giảm 3%</td></tr></table>
    </div>
    """
    page = vinfastvn.parse_page(f"{vinfastvn.SITE}/vinfast-vf-3/", html.encode())
    assert page["promotion_tables"][0][1] == ["Eco", "Giảm 3%"]
    markdown = vinfastvn.to_markdown(page)
    assert "promotion.jpg" in markdown and "| Eco | Giảm 3% |" in markdown


def test_product_information_is_not_dropped_for_mentioning_deposits_or_promotions():
    paragraphs = [
        "Khách đặt cọc trong tháng được giảm 3% theo điều kiện của chương trình.",
        "Đặt cọc 15 triệu để áp dụng chính sách này.",
        "Giảm tối đa 80 triệu theo điều kiện chuyển đổi xe.",
    ]
    html = '<div class="the-content-box" id="tong_quan">'
    html += "".join(f"<p>{text}</p>" for text in paragraphs)
    html += "<p>Liên hệ ngay để nhận báo giá!</p></div>"
    page = vinfastvn.parse_page(f"{vinfastvn.SITE}/vinfast-vf-3/", html.encode())
    assert page["sections"]["tong_quan"]["paragraphs"] == paragraphs


def test_download_images_records_checksum_and_reuses_files(monkeypatch, robots, tmp_path):
    content = b"\x89PNG\r\n\x1a\nexample"
    calls = []

    def open_image(request, timeout):
        calls.append(request.full_url)
        response = io.BytesIO(content)
        response.headers = {"Content-Type": "image/png"}
        return response

    monkeypatch.setattr(vinfastvn, "urlopen", open_image)
    monkeypatch.setattr(vinfastvn.time, "sleep", lambda _: None)
    page = {"images": [{"source_uri": f"{vinfastvn.SITE}/image.png"}]}
    assert vinfastvn.download_images(page, tmp_path, "vf3", robots) == 0
    image = page["images"][0]
    assert (tmp_path / image["local_path"]).read_bytes() == content
    assert image["checksum_sha256"] == hashlib.sha256(content).hexdigest()
    assert image["status"] == "downloaded"
    assert vinfastvn.download_images(page, tmp_path, "vf3", robots) == 0
    assert image["status"] == "present"
    assert len(calls) == 1


def test_image_error_does_not_skip_remaining_images(monkeypatch, robots, tmp_path):
    def open_image(request, timeout):
        response = io.BytesIO(b"example")
        response.headers = {
            "Content-Type": "text/html" if "bad" in request.full_url else "image/webp"
        }
        return response

    monkeypatch.setattr(vinfastvn, "urlopen", open_image)
    monkeypatch.setattr(vinfastvn.time, "sleep", lambda _: None)
    page = {"images": [{"source_uri": f"{vinfastvn.SITE}/{name}.webp"} for name in ("bad", "good")]}
    assert vinfastvn.download_images(page, tmp_path, "vf3", robots) == 1
    assert page["images"][0]["status"] == "error"
    assert page["images"][1]["status"] == "downloaded"


def test_crawl_continues_after_page_failure_and_reports_partial_images(
    monkeypatch, robots, tmp_path, capfd
):
    urls = [f"{vinfastvn.SITE}/vinfast-vf-{number}/" for number in (3, 5)]
    monkeypatch.setattr(vinfastvn, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    monkeypatch.setattr(vinfastvn, "load_robots", lambda: robots)
    monkeypatch.setattr(vinfastvn, "discover_urls", lambda _: urls)
    monkeypatch.setattr(vinfastvn.time, "sleep", lambda _: None)

    def fetch(url):
        if url == urls[0]:
            raise HTTPError(url, 503, "Unavailable", {}, None)
        return (
            b'<h2>Thong So</h2><div class="the-content-box" id="thong_so"><img src="/x.png"></div>'
        )

    def open_image(*args, **kwargs):
        raise OSError("Image unavailable")

    monkeypatch.setattr(vinfastvn, "fetch", fetch)
    monkeypatch.setattr(vinfastvn, "urlopen", open_image)
    assert vinfastvn.main([]) == 1
    output = tmp_path / "processed/vinfastvn"
    report = json.loads((output / "crawl-report.json").read_text())
    assert report["url_count"] == 2
    assert report["failed"] == 1 and report["partial"] == 1
    assert report["pages"][1]["image_errors"] == 1
    page = json.loads((output / "vinfast-vf-5/sections.json").read_text())
    assert page["images"][0]["status"] == "error"
    assert (tmp_path / "raw/vinfastvn/vinfastvn-vinfast-vf-5.html").exists()
