from datetime import date

import pytest
from fastapi.testclient import TestClient

from src.api import deps
from src.api.main import create_app
from src.core.config import get_settings
from src.review.vehicle_admin import checks, detail, overview

TODAY = date(2026, 11, 16)
SOURCE = {"source_locator": "https://vinfastauto.com/x", "source_quote": "q", "from_image": False}
CATALOG = [
    {"model": "VF 5", "group": "SUV", "aliases": ["VF5"]},
    {"model": "VF 5 Plus", "group": "SUV", "aliases": []},
]


def version(model, key, **extra):
    return {
        **SOURCE,
        "model": model,
        "version_key": key,
        "version_name": key,
        "aliases": [],
    } | extra


def price(key, amount, valid_from=date(2026, 1, 1), valid_to=None, **extra):
    row = {
        **SOURCE,
        "version_key": key,
        "list_price_vnd": amount,
        "vat_included": True,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "date_basis": "unspecified",
        "condition": "",
        "choice_group": None,
    }
    return row | extra


def spec(model, attribute, raw, key=None, **extra):
    row = {
        **SOURCE,
        "model": model,
        "version_key": key,
        "attribute": attribute,
        "variant": None,
        "test_cycle": None,
        "value_text": raw,
        "unit": None,
        "raw_value": raw,
    }
    return row | extra


def facts(**kinds):
    base = {
        k: []
        for k in (
            "vehicle_versions",
            "prices",
            "specs",
            "warranty_rules",
            "warranty_exclusions",
            "maintenance_items",
            "colors",
            "promotions",
        )
    }
    return base | kinds


def codes(model, data):
    return sorted(i["code"] for i in checks(model, data, TODAY))


def test_prices_join_by_version_key_and_do_not_leak_between_models():
    data = facts(
        vehicle_versions=[version("VF 5", "vf5-base"), version("VF 5 Plus", "vf5-plus")],
        prices=[price("vf5-base", 458_000_000), price("vf5-plus", 529_000_000)],
    )
    rows = {r["model"]: r for r in overview(CATALOG, data, TODAY)}
    assert rows["VF 5"]["lowest_current_price_vnd"] == 458_000_000
    assert rows["VF 5 Plus"]["lowest_current_price_vnd"] == 529_000_000
    prices = detail("VF 5", CATALOG, data, TODAY)["versions"][0]["prices"]
    assert [p["list_price_vnd"] for p in prices] == [458_000_000]


def test_current_price_window_includes_both_ends():
    data = facts(
        vehicle_versions=[version("VF 5", "a")],
        prices=[price("a", 1, valid_from=TODAY, valid_to=TODAY)],
    )
    assert detail("VF 5", CATALOG, data, TODAY)["versions"][0]["prices"][0]["is_current"]
    expired = facts(
        vehicle_versions=[version("VF 5", "a")],
        prices=[price("a", 1, valid_to=date(2026, 11, 15))],
    )
    assert "version_without_current_price" in codes("VF 5", expired)


def test_version_without_price_stays_visible_and_is_an_error():
    data = facts(
        vehicle_versions=[version("VF 5", "a"), version("VF 5", "b")], prices=[price("a", 1)]
    )
    result = detail("VF 5", CATALOG, data, TODAY)
    assert [v["version_key"] for v in result["versions"]] == ["a", "b"]
    assert result["versions"][1]["prices"] == []
    assert overview(CATALOG, data, TODAY)[0]["issues"]["error"] == 1


def test_same_version_in_two_batches_is_listed_once():
    data = facts(
        vehicle_versions=[version("VF 5", "a"), version("VF 5", "a")],
        prices=[price("a", 1)],
    )
    result = detail("VF 5", CATALOG, data, TODAY)
    assert len(result["versions"]) == 1
    assert len(result["versions"][0]["prices"]) == 1
    assert overview(CATALOG, data, TODAY)[0]["counts"]["vehicle_versions"] == 1


def test_overlap_vat_and_image_checks_cover_price_rows():
    data = facts(
        vehicle_versions=[version("VF 5", "a")],
        prices=[price("a", 1), price("a", 2, vat_included=None, from_image=True)],
    )
    found = codes("VF 5", data)
    assert {"price_overlap", "vat_unknown", "from_image"} <= set(found)
    separate = facts(
        vehicle_versions=[version("VF 5", "a")],
        prices=[price("a", 1), price("a", 2, choice_group="pin")],
    )
    assert "price_overlap" not in codes("VF 5", separate)


def test_spec_conflict_reported_once_per_attribute():
    data = facts(
        specs=[
            spec("VF 5", "range_km", "300"),
            spec("VF 5", "range_km", "326"),
            spec("VF 5", "range_km", "300"),
            spec("VF 5", "seats", "5"),
            spec("VF 5", "seats", "5"),
        ]
    )
    assert codes("VF 5", data).count("spec_conflict") == 1


def test_missing_data_warnings_and_unknown_model():
    assert codes("VF 5", facts()) == [
        "missing_colors",
        "missing_maintenance",
        "missing_prices",
        "missing_promotions",
        "missing_sections",
        "missing_specs",
        "missing_versions",
        "missing_warranty",
    ]
    assert detail("VF 9", CATALOG, facts(), TODAY) is None


def test_color_and_promotion_checks_are_one_line_per_model():
    color = {**SOURCE, "model": "VF 5", "version_key": None, "color_name": None, "hex": "#fff"}
    promo = {
        **SOURCE,
        "model": "VF 5",
        "version_key": None,
        "title": "Tặng phụ kiện",
        "benefit_type": "gift",
        "valid_from": date(2026, 10, 1),
        "valid_to": None,
    }
    data = facts(colors=[color, color], promotions=[promo, promo | {"benefit_type": "other"}])
    found = codes("VF 5", data)
    assert found.count("color_unnamed") == 1
    assert found.count("promotion_no_end_date") == 1
    assert found.count("promotion_unclassified") == 1
    assert all(p["is_current"] for p in detail("VF 5", CATALOG, data, TODAY)["promotions"])
    ended = facts(colors=[color | {"color_name": "Đỏ"}], promotions=[promo | {"valid_to": TODAY}])
    assert not {"color_unnamed", "promotion_no_end_date"} & set(codes("VF 5", ended))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("USE_FAKES", "1")
    get_settings.cache_clear()
    deps._services.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()
    deps._services.cache_clear()


def test_routes_hide_ids_and_report_missing_snapshot(client, monkeypatch):
    assert client.get("/api/v1/admin/vehicles").status_code == 404
    services = deps.get_services()

    data = facts(vehicle_versions=[version("VF 5", "a", doc_id="d", batch_id="b", row_id="r")])
    payload = {
        "snapshot": {"snapshot_id": "s", "activated_at": None, "catalog": CATALOG},
        "facts": data,
    }
    monkeypatch.setattr(services.tools.store, "vehicle_facts", lambda snapshot_id=None: payload)
    body = client.get("/api/v1/admin/vehicles/VF%205").json()
    assert set(body["versions"][0]) >= {"version_key", "source_quote"}
    assert not {"doc_id", "batch_id", "row_id"} & set(body["versions"][0])
    assert client.get("/api/v1/admin/vehicles/VF%209").status_code == 404
