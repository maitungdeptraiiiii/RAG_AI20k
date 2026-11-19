"""Nghiệp vụ tất định của các tool: không dùng LLM, DB hoặc dữ liệu thật."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src.core.errors import RetrievalError
from src.domain.documents import SearchFilter
from src.domain.structured import FEE_TYPES, ReviewedBundle, Spec, WarrantyRule
from src.domain.tools import ToolError
from src.tools.draft_request import requests_write
from src.tools.ownership import add_months
from tests.unit.fakes import load_retrieved
from tests.unit.tool_fixtures import FakeStore, context, registry, row

VF9_ECO = {"model": "VF 9", "version": "vf9eco"}


def call(name, args, ctx=None, **kwargs):
    return registry(**kwargs).call(name, args, ctx or context(), call_id="check-1")


def test_historical_deposit_price_is_not_hidden_by_newer_announcement_in_same_family():
    ctx = context()
    docs = ctx.dataset.documents
    for doc_id, effective in (("old-price", "2026-01-01"), ("new-price", "2026-08-01")):
        docs[doc_id] = dict(
            docs["fx-source"], doc_id=doc_id, doc_family="price-policy", effective_date=effective
        )
    old = dict(
        ctx.dataset.facts["prices"][0],
        doc_id="old-price",
        date_basis="deposit_date",
        valid_to=date(2026, 7, 31),
    )
    new = dict(
        old,
        row_id="new-price-row",
        doc_id="new-price",
        valid_from=date(2026, 8, 1),
        valid_to=None,
        list_price_vnd=200_000_000,
    )
    ctx.dataset.facts["prices"] = [old, new]
    dates = {"deposit_date": "2026-02-01"}
    result = call("get_vehicle_info", {"vehicles": [VF9_ECO], "date_context": dates}, ctx)
    (version,) = result.result["vehicles"][0]["versions"]
    assert [p["list_price_vnd"] for p in version["prices"]] == [100_000_000]
    cost = call(
        "estimate_on_road_cost", VF9_ECO | {"province": "Hà Nội", "date_context": dates}, ctx
    )
    assert cost.status == "ok" and cost.result["vehicle"]["list_price_vnd"] == 100_000_000


def test_tools_schema_has_one_input_source():
    tools = registry().tools
    assert set(tools) == {
        "search_docs",
        "get_vehicle_info",
        "filter_vehicles",
        "estimate_on_road_cost",
        "estimate_installment",
        "find_location",
        "check_warranty",
        "maintenance_schedule",
        "draft_request",
    }
    for tool in tools.values():
        assert tool.schema()["function"]["parameters"] == tool.input_model.model_json_schema()
    assert len(registry().schemas()) == 8


def test_provider_error_does_not_expose_raw_error_details_to_agent():
    class FailedRetriever:
        def search(self, *args):
            raise RetrievalError("provider-error-secret-value")

    error = call("search_docs", {"query": "fixture"}, retriever=FailedRetriever())
    assert error.code == "internal"
    assert "secret-value" not in error.message


def test_unknown_tool_invalid_json_extra_fields_and_negative_values_are_not_executed():
    assert call("execute_sql", {}).code == "invalid_input"
    assert call("filter_vehicles", "{").code == "invalid_input"
    assert call("filter_vehicles", {"admin": True}).code == "invalid_input"
    assert call("check_warranty", {"odometer_km": -1}).code == "invalid_input"


def test_filter_vehicles_by_group_and_budget_and_missing_snapshot_is_no_data():
    ctx = context()
    result = call("filter_vehicles", {"group": "suv"}, ctx)
    assert [(v["model"], v["from_price_vnd"]) for v in result.result["vehicles"]] == [
        ("VF 9", 100_000_000)
    ]
    assert call("filter_vehicles", {"budget_max_vnd": 99_999_999}, ctx).status == "no_data"
    result = call("filter_vehicles", {"seats_min": 7}, ctx)
    assert result.result["unsupported_criteria"] == ["seats_min"]
    assert "VF 3" in result.result["without_price"]
    ctx.snapshot_id = None
    assert call("filter_vehicles", {}, ctx).status == "no_data"
    assert call("filter_vehicles", {"group": "unknown"}).missing_fields == ["group"]


def _spec_fixture():
    """VF 9 Eco (100tr) dùng quãng đường cấp mẫu 500 km; VF 9 Plus (120tr) có dòng riêng 450 km;
    VF 3 có giá nhưng chưa có thông số."""
    ctx = context()
    facts = ctx.dataset.facts
    facts["vehicle_versions"] += [
        row("version", model="VF 9", version_key="vf9-plus", version_name="VF 9 Plus", aliases=[]),
        row("version", model="VF 3", version_key="vf3-base", version_name="VF 3", aliases=[]),
    ]
    for version, price in (("vf9-plus", 120_000_000), ("vf3-base", 50_000_000)):
        facts["prices"].append(
            dict(
                facts["prices"][0],
                row_id=f"price-{version}",
                version_key=version,
                list_price_vnd=price,
            )
        )
    facts["specs"].append(
        dict(
            facts["specs"][0],
            row_id="spec-plus",
            version_key="vf9-plus",
            value_num=Decimal("450"),
            raw_value="450",
        )
    )
    return ctx


def test_filter_vehicles_by_range_uses_version_rows_and_reports_cycle_and_unknown():
    ctx = _spec_fixture()
    result = call("filter_vehicles", {"range_km_min": 480}, ctx)
    (vf9,) = result.result["vehicles"]
    assert (vf9["version_name"], vf9["matching_versions"]) == ("VF 9 Eco", ["VF 9 Eco"])
    assert vf9["specs"] == {"range_km": Decimal("500")}
    assert "quãng đường so theo chu trình WLTP" in result.result["assumptions"]
    assert result.result["unknown_specs"] == ["VF 3"]  # Không loại im lặng
    assert any("VF 3" in w for w in result.warnings)
    assert any(s.ref.startswith("table:specs/") for s in result.sources)
    # Cả hai phiên bản đạt 400: lấy giá thấp nhất, ghi đủ phiên bản đạt
    (vf9,) = call("filter_vehicles", {"range_km_min": 400}, ctx).result["vehicles"]
    assert vf9["matching_versions"] == ["VF 9 Eco", "VF 9 Plus"]
    assert vf9["from_price_vnd"] == 100_000_000


def test_filter_vehicles_model_with_data_below_limit_is_excluded_not_unknown():
    result = call("filter_vehicles", {"range_km_min": 600}, _spec_fixture())
    assert result.status == "no_data"
    assert result.result["unknown_specs"] == ["VF 3"]


def test_filter_vehicles_without_spec_rows_does_not_filter():
    result = call("filter_vehicles", {"seats_min": 7, "range_km_min": 400}, _spec_fixture())
    assert result.result["unsupported_criteria"] == ["seats_min"]
    assert [v["model"] for v in result.result["vehicles"]] == ["VF 9"]  # range vẫn lọc


def test_vehicle_resolves_alias_falls_back_model_spec_and_keeps_cycle():
    result = call(
        "get_vehicle_info",
        {
            "vehicles": [{"model": "VF9", "version": "vf9eco"}],
            "include": ["specs"],
            "attributes": ["range_km", "battery_kwh"],
        },
    )
    assert result.status == "ok"
    vehicle = result.result["vehicles"][0]
    assert vehicle["model"] == "VF 9"
    assert vehicle["specs"][0]["test_cycle"] == "WLTP"
    assert vehicle["specs"][0]["values"] == [Decimal(500)]
    assert vehicle["missing_attributes"] == ["battery_kwh"]
    assert all(s.doc_id == "fx-source" for s in result.sources)


def test_tool_cannot_widen_model_filter_or_doc_ids():
    ctx = context(filters=SearchFilter(model="VF 3"))
    assert call("get_vehicle_info", {"vehicles": [{"model": "VF 9"}]}, ctx).status == "need_info"
    ctx = context(filters=SearchFilter(doc_ids=[]))
    assert call("get_vehicle_info", {"vehicles": [VF9_ECO]}, ctx).status == "need_info"
    assert call("filter_vehicles", {}, ctx).status == "no_data"


def test_price_date_basis_requires_the_actual_date_and_checks_expiry():
    ctx = context()
    price = ctx.dataset.facts["prices"][0]
    price.update(date_basis="deposit_date", valid_to=date(2026, 3, 1))
    result = call("get_vehicle_info", {"vehicles": [VF9_ECO]}, ctx)
    assert result.missing_fields == ["deposit_date"]

    def prices(deposit):
        result = call(
            "get_vehicle_info",
            {"vehicles": [VF9_ECO], "date_context": {"deposit_date": deposit}},
            ctx,
        )
        return result.result["vehicles"][0]["versions"][0]["prices"] if result.result else []

    assert prices("2026-03-01")[0]["list_price_vnd"] == 100_000_000
    assert not prices("2026-03-02")


def test_conflicting_price_never_used_to_compute_cost():
    ctx = context()
    ctx.dataset.facts["prices"].append(
        ctx.dataset.facts["prices"][0]
        | {
            "row_id": "fx-price-other",
            "list_price_vnd": 120_000_000,
        }
    )
    result = call("estimate_on_road_cost", VF9_ECO | {"province": "hanoi"}, ctx)
    assert result.status == "conflict"
    assert "total_known_vnd" not in result.result
    assert len(result.sources) == 2


def test_policy_choice_is_distinct_from_conflict_and_can_be_selected():
    ctx = context()
    ctx.dataset.facts["prices"][0]["choice_group"] = "fx-choice"
    ctx.dataset.facts["prices"].append(
        ctx.dataset.facts["prices"][0]
        | {
            "row_id": "fx-price-option",
            "list_price_vnd": 120_000_000,
            "condition": "Lựa chọn B",
        }
    )
    args = VF9_ECO | {"province": "hanoi"}
    result = call("estimate_on_road_cost", args, ctx)
    assert result.status == "need_info"
    assert result.missing_fields == ["policy_choice_ref"]
    choice = result.result["choices"][1]["ref"]
    result = call("estimate_on_road_cost", args | {"policy_choice_ref": choice}, ctx)
    assert result.result["vehicle"]["list_price_vnd"] == 120_000_000


def test_spec_conflict_is_kept_and_different_cycles_are_separate():
    ctx = context()
    original = ctx.dataset.facts["specs"][0]
    ctx.dataset.facts["specs"].extend(
        [
            original | {"row_id": "fx-spec-other", "value_num": Decimal(501)},
            original | {"row_id": "fx-spec-nedc", "value_num": Decimal(600), "test_cycle": "NEDC"},
        ]
    )
    result = call("get_vehicle_info", {"vehicles": [VF9_ECO], "include": ["specs"]}, ctx)
    specs = {r["test_cycle"]: r for r in result.result["vehicles"][0]["specs"]}
    assert specs["WLTP"]["conflict"] is True and len(specs["WLTP"]["values"]) == 2
    assert specs["NEDC"]["conflict"] is False


@pytest.mark.parametrize(
    ("when", "km", "coverage"),
    [
        ("2026-11-09", 10000, "covered"),
        ("2026-11-10", 10000, "not_covered"),
        ("2026-11-09", 10001, "not_covered"),
    ],
)
def test_warranty_calendar_anniversary_and_km_boundaries(when, km, coverage):
    result = call(
        "check_warranty",
        {
            "model": "vf9",
            "purchase_date": "2025-11-09",
            "odometer_km": km,
            "component": "pin",
            "as_of": when,
        },
    )
    assert result.result["coverage"] == coverage
    assert result.result["conditions_to_confirm"][0]["condition_key"] == "damage"


def test_calendar_leap_year_and_month_end():
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_warranty_missing_start_and_rule_conflict():
    ctx = context()
    args = {"model": "VF 9", "purchase_date": "2025-11-09", "component": "pin", "odometer_km": 1}
    ctx.dataset.facts["warranty_rules"][0]["start_basis"] = "activation_date"
    assert call("check_warranty", args, ctx).missing_fields == ["activation_date"]
    ctx.dataset.facts["warranty_rules"].append(
        ctx.dataset.facts["warranty_rules"][0]
        | {
            "row_id": "fx-rule-2",
            "max_months": 24,
        }
    )
    assert call("check_warranty", args, ctx).status == "conflict"


def test_maintenance_marks_due_now_and_does_not_extrapolate():
    args = {"model": "VF9", "odometer_km": 5000, "months_in_use": 2}
    result = call("maintenance_schedule", args)
    assert result.result["due_now"][0]["milestone_km"] == 5000
    assert result.result["next"]["milestone_km"] == 10000
    result = call("maintenance_schedule", args | {"odometer_km": 20000})
    assert result.status == "no_data"
    assert result.result["next"] is None


def test_maintenance_missing_dimension_is_explicit():
    result = call("maintenance_schedule", {"model": "VF9", "odometer_km": 10})
    assert result.result["partial"] is True
    assert result.missing_fields == ["months_in_use"]


def test_cost_partial_and_integer_rounding_region_priority():
    ctx = context()
    args = {"model": "VF 9", "version": "VF9Eco", "province": "Hà Nội"}
    result = call("estimate_on_road_cost", args, ctx)
    assert result.result["total_known_vnd"] == 100_000_000
    assert result.result["not_included"] == list(FEE_TYPES)
    for i, fee_type in enumerate(FEE_TYPES):
        ctx.dataset.facts["fee_rules"].append(
            row(
                "fee" + str(i),
                fee_type=fee_type,
                region="*",
                vehicle_class="fx-class",
                calc="fixed_vnd",
                amount_vnd=i + 1,
                rate=None,
                valid_from=date(2020, 1, 1),
                valid_to=None,
                condition="",
            )
        )
    first = ctx.dataset.facts["fee_rules"][0]
    ctx.dataset.facts["fee_rules"].append(
        first
        | {
            "row_id": "fx-fee-local",
            "region": "hanoi",
            "calc": "rate_of_price",
            "amount_vnd": None,
            "rate": Decimal("0.000000015"),
        }
    )
    result = call("estimate_on_road_cost", args, ctx)
    assert result.result["complete"] is True
    assert result.result["items"][0]["amount_vnd"] == 2
    # Khoản đầu theo tỉnh = 2 (làm tròn), các khoản còn lại 2..len(FEE_TYPES). Số trả về đã gồm
    # VAT: TNDS 4 đ × 1,1 = 4,4 → 4; giá dịch vụ đăng kiểm 5 đ × 1,1 = 5,5 → 6.
    amounts = {i["fee_type"]: i["amount_vnd"] for i in result.result["items"]}
    assert amounts["compulsory_insurance_1y"] == 4 and amounts["inspection_fee"] == 6
    fees = 2 + sum(range(2, len(FEE_TYPES) + 1))
    assert result.result["total_known_vnd"] == 100_000_000 + fees + 1
    for vat in (None, False):
        ctx.dataset.facts["prices"][0]["vat_included"] = vat
        partial = call("estimate_on_road_cost", args, ctx)
        assert partial.result["complete"] is False
        assert partial.result["not_included"] == ["vat"]


def test_draft_guard_requires_current_user_intent_and_same_request_warranty():
    store = FakeStore()
    args = {"kind": "warranty_request", "model": "VF9", "summary": "Kiểm thử"}
    assert isinstance(call("draft_request", args, store=store), ToolError)
    ctx = context(question="Tạo yêu cầu bảo hành", write_allowed=True)
    assert call("draft_request", args, ctx, store=store).code == "not_permitted"
    result = call(
        "check_warranty",
        {"model": "VF9", "purchase_date": "2026-01-01", "odometer_km": 5, "component": "pin"},
        ctx,
    )
    assert result.status == "ok"
    result = call("draft_request", args | {"warranty_check_ref": "check-1"}, ctx, store=store)
    assert result.status == "ok"
    assert store.created
    assert "secret-contact-token" not in result.model_dump_json()
    assert ctx.actions[0]["token"] == "secret-contact-token"
    assert call("draft_request", args, ctx, store=store).code == "not_permitted"


def test_write_negation_is_not_permission():
    assert requests_write("Đăng ký lái thử VF 3")
    assert requests_write("Tạo giúp tôi yêu cầu bảo hành")
    assert not requests_write("Đừng gửi yêu cầu bảo hành")
    assert not requests_write("Tôi chưa định đăng ký lái thử")
    assert not requests_write("Hướng dẫn cách đăng ký lái thử")
    assert not requests_write("Đăng ký lái thử như thế nào?")
    assert not requests_write("Tôi muốn biết thủ tục tạo yêu cầu bảo hành")
    assert not requests_write("Tài liệu có nói về bảo hành")


def test_search_uses_intersection_and_returns_original_chunks():
    hit = load_retrieved()[0]
    ctx = context(filters=SearchFilter(doc_ids=[hit.chunk.doc_id]))
    documents = {
        hit.chunk.doc_id: {
            "doc_id": hit.chunk.doc_id,
            "title": "Fixture",
            "model": "VF 8",
            "model_year": 2024,
            "doc_type": "manual",
            "language": "vi",
            "vehicle_group": "SUV",
            "source_uri": "https://example.test/manual",
            "retrieved_at": "2020-01-01T00:00:00Z",
        },
        "other-doc": {"doc_id": "other-doc", "title": "Khác", "model": "VF 8"},
    }
    seen = []

    def search(query, top_k, filters):
        seen.append(filters)
        return [hit]

    result = call(
        "search_docs",
        {"query": "fixture", "model": "VF 8"},
        ctx,
        retriever=SimpleNamespace(search=search),
        documents=documents,
    )
    assert result.result["hits"][0]["text"] == hit.chunk.text
    assert seen[0].doc_ids == [hit.chunk.doc_id]
    assert ctx.chunks[hit.chunk.chunk_id] == hit


def test_reviewed_input_types_reject_inconsistent_values():
    with pytest.raises(ValidationError):
        Spec(
            source_locator="p1",
            source_quote="x",
            model="VF 9",
            attribute="range_km",
            raw_value="500",
            value_num=500,
            value_text="500",
        )
    with pytest.raises(ValidationError):
        WarrantyRule(source_locator="p1", source_quote="x", model="VF 9", component_group="pin")
    with pytest.raises(ValidationError):
        ReviewedBundle(
            doc_id="fx",
            checksum_sha256="a" * 64,
            doc_family="fx",
            reviewed_by="test",
            extractor_version="v1",
            validity_review_status="rejected",
        )


def test_vinfastvn_bundle_keeps_list_price_only_and_dates_from_page():
    from scripts.ingest_tool_data import vinfastvn_bundle
    from src.domain.documents import Document

    doc = Document(
        doc_id="vinfastvn-vinfast-vf-3",
        title="VF 3",
        source_uri="https://vinfastvn.vn/vinfast-vf-3/",
        format="markdown",
        doc_type="vehicle_profile",
        model="VF 3",
        checksum_sha256="a" * 64,
        retrieved_at="2026-11-06T12:00:00+07:00",
    )
    page = {
        "retrieved_at": "2026-11-06T12:00:00+07:00",
        "page_date_modified": "2026-10-10T08:00:00+07:00",
        "price_notes": ["Giá trên đã bao gồm VAT"],
        "prices": [
            {"version": "VinFast VF3 Eco", "list_price": "285.000.000 VND", "promo_price": "1"},
            {"version": "VinFast VF3 Plus", "list_price": "", "promo_price": "2"},
        ],
    }
    bundle = vinfastvn_bundle(doc, page)
    assert [v.version_key for v in bundle.vehicle_versions] == ["vinfast-vf3-eco"]
    price = bundle.prices[0]
    assert (price.list_price_vnd, price.vat_included, str(price.valid_from)) == (
        285000000,
        True,
        "2026-10-10",
    )
    assert bundle.reviewed_by == "auto:vinfastvn-v4"
    assert bundle.colors == [] and bundle.promotions == []


def test_vinfastvn_colors_and_promotions_keep_only_what_page_states():
    from scripts.ingest_tool_data import vinfastvn_bundle
    from src.domain.documents import Document

    doc = Document(
        doc_id="vinfastvn-vinfast-vf-5",
        title="VF 5",
        source_uri="https://vinfastvn.vn/vinfast-vf-5/",
        format="markdown",
        doc_type="vehicle_profile",
        model="VF 5",
        checksum_sha256="a" * 64,
        retrieved_at="2026-11-06T12:00:00+07:00",
    )
    page = {
        "retrieved_at": "2026-11-06T12:00:00+07:00",
        "page_date_modified": "2026-10-11T00:00:44+07:00",
        "prices": [],
        "colors": [
            {
                "group": "basic",
                "index": 0,
                "label": "Màu cơ bản #dd3333",
                "hex": "#dd3333",
                "swatch_uri": None,
                "image_uri": "https://x/vf5-91.png",
                "group_label": "MÀU CƠ BẢN",
            },
            {
                "group": "advanced",
                "index": 3,
                "label": "Màu nâng cao",
                "hex": None,
                "swatch_uri": "https://x/111U.webp",
                "image_uri": "https://x/11.webp",
                "group_label": "MÀU NÂNG CAO + 8.000.000 VNĐ",
            },
        ],
        "promotions": [
            "🎯 ƯU ĐÃI VINFAST VF 5 MỚI NHẤT:",
            "Đặt cọc 15 triệu",
            "Miễn 100% thuế trước bạ",
            "Vì tương lai xanh giảm 9%",
            "Giảm tới 80 triệu VNĐ đối với khách hàng là chủ sở hữu đầu tiên của xe xăng VinFast",
            "Giảm 61 triệu đặt cọc sớm",
            "Ưu đãi riêng xin vui lòng liên hệ",
            "Sạc pin miễn phí 3 năm tại các trạm sạch V-GREEN tới hết 2/2029",
            "Bảo hành 7 năm hoặc 160.000km",
            "Tặng ngay gói phụ kiện (Liên hệ)",
        ],
    }
    bundle = vinfastvn_bundle(doc, page)
    basic, advanced = bundle.colors
    assert (basic.color_name, basic.hex, basic.surcharge_vnd) == (None, "#dd3333", None)
    assert (advanced.swatch_uri, advanced.surcharge_vnd) == ("https://x/111U.webp", 8_000_000)
    rows = {p.title: p for p in bundle.promotions}
    assert [p.benefit_type for p in bundle.promotions] == [
        "fee_waiver",
        "discount_percent",
        "discount_vnd",
        "discount_vnd",
        "free_service",
        "gift",
    ]
    first_owner = rows[page["promotions"][4]]
    assert (first_owner.amount_vnd, first_owner.up_to) == (80_000_000, True)
    assert first_owner.eligibility.startswith("khách hàng là chủ sở hữu")
    assert rows["Giảm 61 triệu đặt cọc sớm"].amount_vnd == 61_000_000
    assert rows["Vì tương lai xanh giảm 9%"].percent == 9
    # "tới hết 2/2029" là hạn quyền lợi, không phải hạn chương trình
    assert all(p.valid_to is None for p in bundle.promotions)
    assert {str(p.valid_from) for p in bundle.promotions} == {"2026-10-11"}


def test_color_and_promotion_models_reject_invalid_rows():
    from src.domain.structured import Promotion, VehicleColor

    source = {"source_locator": "x", "source_quote": "q"}
    with pytest.raises(ValidationError):
        VehicleColor(model="VF 5", color_group="basic", **source)
    with pytest.raises(ValidationError):
        Promotion(
            model="VF 5",
            title="t",
            benefit_type="discount_percent",
            valid_from="2026-01-01",
            **source,
        )
    with pytest.raises(ValidationError):
        Promotion(
            model="VF 5",
            title="t",
            benefit_type="discount_vnd",
            amount_vnd=1,
            percent=1,
            valid_from="2026-01-01",
            **source,
        )


def test_table_payload_for_llm_drops_empty_fields_but_keeps_zero_and_lists():
    from src.agent.loop import _compact

    value = {"a": None, "b": "", "c": 0, "d": False, "e": [], "f": [{"g": None, "h": 1}]}
    assert _compact(value) == {"c": 0, "d": False, "e": [], "f": [{"h": 1}]}
