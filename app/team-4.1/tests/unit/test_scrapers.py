import pytest

from scripts.scrape_locators import classify, load_rows, parse_point
from scripts.scrape_vinfastvn import CarPage, page_slug, parse_page

HANOI, HCMC = "2483", "5072"
BODY = "VF 9 là mẫu SUV điện cỡ lớn với không gian rộng rãi cho cả gia đình khi đi đường dài."
PAGE = f"""
<title>VF 9</title>
<table><tr><td>VF 9 Eco</td><td><span>1.348.000.000 VND</span></td><td>1.226.680.000 VND</td></tr>
</table>
<h2>Tổng Quan VinFast VF 9</h2>
<p>Liên hệ ngay Hotline để nhận ưu đãi tốt nhất trong tháng này cho khách hàng mua xe.</p>
<p>{BODY}</p>
<p>Hình ảnh xe VINFAST VF9 tại VinFast Việt Nam cho khách hàng tham khảo trước khi mua.</p>
<h2>Ngoại Thất VinFast VF 9</h2>
<img src="/wp-content/uploads/a.png"><img src="/wp-content/uploads/a.png">
<h2>Hình ảnh VinFast VF 9</h2>
<p>{BODY} Đoạn này nằm ngoài các mục cần lấy.</p>
"""


@pytest.mark.parametrize(
    ("province_id", "address", "label", "expected"),
    [
        (HANOI, "Cầu Giấy, Hà Nội", HANOI, (HANOI, "id+geo", False)),
        (HANOI, "Số 455 Hoàng Quốc Việt", HCMC, (HCMC, "geo_over_id", True)),
        (None, "Biên Hoà, Đồng Nai", HCMC, (None, None, False)),
        (HANOI, "Mỹ Đức", None, (HANOI, "id_only", True)),
        (None, "123 Xa lộ Hà Nội", HCMC, (HCMC, "geo_only", False)),
    ],
)
def test_classify_reconciles_id_geo_and_address(province_id, address, label, expected) -> None:
    assert classify(province_id, address, True, label, 1.0) == expected


def test_classify_flags_rows_without_coordinates() -> None:
    assert classify(HCMC, "Thủ Đức", False, None, 0) == (HCMC, "no_valid_coords", True)


def test_parse_point_fixes_swapped_coordinates() -> None:
    assert parse_point({"lat": "106.6", "lng": "10.7"}) == (10.7, 106.6)
    assert parse_point({"lat": "1.0", "lng": "1.0"}) is None


def test_load_rows_rejects_empty_source() -> None:
    with pytest.raises(ValueError):
        load_rows(b'{"data": []}')


def test_parse_page_keeps_content_and_drops_sales_text() -> None:
    page = parse_page("https://vinfastvn.vn/vinfast-vf-9/", PAGE.encode())

    assert page["sections"]["tong_quan"]["paragraphs"] == [BODY]
    assert page["sections"]["ngoai_that"]["images"] == [
        "https://vinfastvn.vn/wp-content/uploads/a.png"
    ]
    assert page["prices"] == [
        {
            "version": "VF 9 Eco",
            "list_price": "1.348.000.000 VND",
            "promo_price": "1.226.680.000 VND",
        }
    ]


def test_car_page_ignores_navigation_text() -> None:
    parser = CarPage()
    parser.feed(f"<h2>An Toàn VF 9</h2><nav><p>{BODY}</p></nav>")

    assert parser.sections["an_toan"]["paragraphs"] == []


@pytest.mark.parametrize(
    "url",
    ["http://vinfastvn.vn/vinfast-vf-9/", "https://example.com/vf-9/", "https://vinfastvn.vn/"],
)
def test_page_slug_rejects_urls_outside_site(url: str) -> None:
    with pytest.raises(ValueError):
        page_slug(url)
