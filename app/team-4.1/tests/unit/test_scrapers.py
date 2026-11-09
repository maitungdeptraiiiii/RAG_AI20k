import pytest

from scripts.scape.locators import classify, load_rows, parse_point

HANOI, HCMC = "2483", "5072"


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
