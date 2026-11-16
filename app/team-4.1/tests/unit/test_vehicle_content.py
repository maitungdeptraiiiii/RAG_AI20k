"""Đời xe, ưu đãi, mô tả nội/ngoại thất: tra đúng bảng theo mẫu + đời, không lẫn đời/mẫu."""

from datetime import date

from tests.unit.tool_fixtures import TODAY, context, dataset, registry, row

OLD, NEW = "vf-9", "vf-9-all-new"


def line_context():
    base = dataset()
    facts = dict(base.facts)
    facts["vehicle_versions"] = [
        row(
            "v1",
            model="VF 9",
            version_key="vf9-eco",
            version_name="VF 9 Eco",
            aliases=[],
            line_key=OLD,
            line_name="VF 9",
        ),
        row(
            "v2",
            model="VF 9",
            version_key="vf9-all-new",
            version_name="VF 9 All New",
            aliases=[],
            line_key=NEW,
            line_name="VF 9 All New",
        ),
    ]
    facts["prices"] = [
        *base.facts["prices"],
        row(
            "p2",
            version_key="vf9-all-new",
            list_price_vnd=200_000_000,
            vat_included=True,
            valid_from=date(2026, 1, 1),
            valid_to=None,
            date_basis="unspecified",
            condition="",
            choice_group=None,
        ),
    ]
    facts["colors"] = [
        row(
            "c1",
            model="VF 9",
            line_key=OLD,
            color_group="basic",
            color_name=None,
            hex="#ffffff",
            surcharge_vnd=None,
        ),
        row(
            "c2",
            model="VF 9",
            line_key=NEW,
            color_group="advanced",
            color_name=None,
            hex=None,
            surcharge_vnd=12_000_000,
        ),
        row(
            "c3",
            model="VF 3",
            line_key=None,
            color_group="basic",
            color_name="Đỏ",
            hex="#ff0000",
            surcharge_vnd=None,
        ),
    ]
    promo = {
        "benefit_type": "gift",
        "percent": None,
        "amount_vnd": None,
        "up_to": False,
        "eligibility": "",
        "valid_from": date(2026, 1, 1),
        "valid_to": None,
    }
    facts["promotions"] = [
        row("pr1", model="VF 9", line_key=OLD, title="Ưu đãi đời cũ", **promo),
        row("pr2", model="VF 9", line_key=NEW, title="Ưu đãi All New", **promo),
        row("pr3", model="VF 9", line_key=None, title="Ưu đãi chung", **promo),
        row(
            "pr4",
            model="VF 9",
            line_key=OLD,
            title="Đã hết hạn",
            **promo | {"valid_to": date(2026, 2, 1)},
        ),
        row("pr5", model="VF 3", line_key=None, title="Ưu đãi VF 3", **promo),
    ]
    facts["vehicle_sections"] = [
        row("s1", model="VF 9", line_key=OLD, section="interior", seq=1, text="Nội thất cũ 2"),
        row("s2", model="VF 9", line_key=OLD, section="interior", seq=0, text="Nội thất cũ 1"),
        row("s3", model="VF 9", line_key=NEW, section="overview", seq=0, text="Tổng quan mới"),
        row("s4", model="VF 3", line_key=None, section="interior", seq=0, text="Nội thất VF 3"),
    ]
    ctx = context()
    ctx.dataset = base.model_copy(update={"facts": facts})
    return ctx


def call(name, args, ctx):
    return registry().call(name, args, ctx)


def titles(result):
    return {p["title"] for line in result.result["lines"] for p in line["promotions"]}


def test_promotions_split_by_line_and_never_leak_other_models_or_expired():
    ctx = line_context()
    both = call("get_promotions", {"model": "VF 9"}, ctx)
    assert both.status == "ok"
    assert titles(both) == {"Ưu đãi đời cũ", "Ưu đãi All New", "Ưu đãi chung"}
    assert any("nhiều đời" in w for w in both.warnings)
    assert any("hạn kết thúc" in w for w in both.warnings)
    new = call("get_promotions", {"model": "VF 9", "line": "All New"}, ctx)
    assert titles(new) == {"Ưu đãi All New", "Ưu đãi chung"}
    typed = call("get_promotions", {"model": "VF 9 All New"}, ctx)
    assert typed.result["line_key"] == NEW
    assert titles(typed) == titles(new)
    assert TODAY > date(2026, 2, 1)  # pr4 đã hết hạn tại ngày truy vấn


def test_bare_model_name_does_not_pick_the_old_line():
    result = call("get_promotions", {"model": "VF 9"}, line_context())
    assert result.result["line_key"] is None


def test_unknown_line_asks_back_with_choices():
    result = call("get_promotions", {"model": "VF 9", "line": "Lux"}, line_context())
    assert result.status == "need_info"
    assert result.result["lines"] == ["VF 9", "VF 9 All New"]


def test_features_return_whole_section_in_order_and_fall_back_to_overview():
    ctx = line_context()
    old = call("get_vehicle_features", {"model": "VF 9", "line": "VF 9"}, ctx)
    (line,) = old.result["lines"]
    assert line["sections"]["interior"]["paragraphs"] == ["Nội thất cũ 1", "Nội thất cũ 2"]
    new = call("get_vehicle_features", {"model": "VF 9", "line": "All New"}, ctx)
    assert new.result["lines"][0]["sections"]["overview"]["paragraphs"] == ["Tổng quan mới"]
    assert any("chỉ có mục tổng quan" in w for w in new.warnings)
    assert call("get_vehicle_features", {"model": "VF 3"}, ctx).result["lines"][0]["sections"][
        "interior"
    ]["paragraphs"] == ["Nội thất VF 3"]


def test_features_missing_section_is_no_data():
    result = call(
        "get_vehicle_features",
        {"model": "VF 9", "line": "VF 9", "sections": ["safety"]},
        line_context(),
    )
    assert result.status == "no_data"


def test_vehicle_info_filters_versions_prices_and_colors_by_line():
    ctx = line_context()
    new = call("get_vehicle_info", {"model": "VF 9", "line": "All New"}, ctx)
    assert [v["version_key"] for v in new.result["versions"]] == ["vf9-all-new"]
    assert list(new.result["prices"]) == ["vf9-all-new"]
    assert [c["surcharge_vnd"] for c in new.result["colors"]] == [12_000_000]
    by_version = call("get_vehicle_info", {"version": "vf9eco"}, ctx)
    assert by_version.result["line_key"] == OLD
    assert [c["hex"] for c in by_version.result["colors"]] == ["#ffffff"]
    both = call("get_vehicle_info", {"model": "VF 9"}, ctx)
    assert len(both.result["colors"]) == 2
    assert any("nhiều đời" in w for w in both.warnings)
    assert any("không có tên màu" in w for w in both.warnings)
