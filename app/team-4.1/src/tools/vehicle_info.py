"""Danh mục, resolve phiên bản, thông số và giá theo đúng loại ngày."""

import json

from src.domain.tools import ToolResult, ToolSource
from src.tools.catalog import name_key
from src.tools.common import (
    day,
    facts,
    lines_for,
    model_for,
    model_from_line,
    need,
    no_data,
    price_rows,
    resolve_line,
    resolve_version,
    source,
    sources,
)


def select_prices(rows, at, dates):
    dates = dates.model_dump()
    missing, selected = set(), []
    for row in rows:
        basis = row["date_basis"]
        when = at if basis == "unspecified" else dates.get(basis)
        if when is None:
            missing.add(basis)
            continue
        if day(row["valid_from"]) <= when and (
            row["valid_to"] is None or when <= day(row["valid_to"])
        ):
            selected.append(row)
    # Chỉ thay thông báo mở trong cùng điều kiện, loại ngày và nhóm lựa chọn.
    newest = {}
    for row in selected:
        if row["valid_to"] is None:
            key = (row["date_basis"], row["condition"], row["choice_group"])
            newest[key] = max(newest.get(key, day(row["valid_from"])), day(row["valid_from"]))
    selected = [
        r
        for r in selected
        if r["valid_to"] is not None
        or day(r["valid_from"]) == newest[(r["date_basis"], r["condition"], r["choice_group"])]
    ]
    different = len({r["list_price_vnd"] for r in selected}) > 1
    choice = (
        bool(selected)
        and all(r["choice_group"] for r in selected)
        and len({r["choice_group"] for r in selected}) == 1
    )
    status = "need_info" if missing else "conflict" if different and not choice else "ok"
    return selected, status, sorted(missing)


def list_vehicles(args, ctx):
    catalog = ctx.dataset.catalog
    groups = sorted({v["group"] for v in catalog})
    if args.group and args.group.upper() not in groups:
        return need("group", result={"groups": groups})
    versions = facts(ctx, "vehicle_versions", args.as_of)
    rows = []
    for vehicle in catalog:
        if args.group and vehicle["group"] != args.group.upper():
            continue
        if ctx.filters and ctx.filters.model and model_for(vehicle["model"], ctx) is None:
            continue
        own = [v for v in versions if v["model"] == vehicle["model"]]
        keys = {v["version_key"] for v in own}
        available = []
        for kind, label in (
            ("specs", "specs"),
            ("prices", "prices"),
            ("warranty_rules", "warranty"),
            ("maintenance_items", "maintenance"),
        ):
            if any(
                r.get("model") == vehicle["model"] or r.get("version_key") in keys
                for r in facts(ctx, kind, args.as_of)
            ):
                available.append(label)
        at = args.as_of or ctx.as_of
        current = any(
            p["version_key"] in keys
            and day(p["valid_from"]) <= at
            and (p["valid_to"] is None or day(p["valid_to"]) >= at)
            for p in price_rows(ctx)
        )
        rows.append(
            vehicle
            | {
                "versions": list(
                    {
                        v["version_key"]: {
                            "version_key": v["version_key"],
                            "version_name": v["version_name"],
                        }
                        for v in own
                    }.values()
                ),
                "has_current_price": current if ctx.dataset.snapshot_id else None,
                "data": available if ctx.dataset.snapshot_id else None,
            }
        )
    catalog_source = ToolSource(
        kind="catalog",
        ref="catalog:vehicles/" + ctx.dataset.catalog_hash,
        title="Danh mục xe do team quản lý",
        source_uri="catalog://vehicles.yaml",
        locator="vehicles",
        quote=", ".join(r["model"] for r in rows)[:300],
    )
    return ToolResult(
        status="ok",
        result={"vehicles": rows},
        sources=[catalog_source],
        warnings=[
            "Danh mục không xác nhận xe đang bán; có giá không đồng nghĩa còn hàng",
            *(
                []
                if ctx.dataset.snapshot_id
                else ["Chưa phát hành snapshot; coverage chưa được kiểm tra"]
            ),
        ],
    )


def get_vehicle_info(args, ctx):
    at = args.as_of or ctx.as_of
    if not args.model and not args.version:
        return need("model", result={"models": [v["model"] for v in ctx.dataset.catalog]})
    resolved = resolve_version(args.version, ctx, at) if args.version else None
    if args.version and resolved is None:
        return need(
            "version",
            result={
                "versions": sorted({v["version_key"] for v in facts(ctx, "vehicle_versions", at)})
            },
        )
    model = (
        model_for(args.model, ctx) or model_from_line(args.model, ctx, at)
        if args.model
        else model_for(resolved[0], ctx)
    )
    if model is None or (resolved and resolved[0] != model):
        return need("model", result={"models": [v["model"] for v in ctx.dataset.catalog]})
    key = resolved[1] if resolved else None
    versions = [v for v in facts(ctx, "vehicle_versions", at) if v["model"] == model]
    # Đời xe: theo phiên bản đã chọn, hoặc tham số line, hoặc tên gõ khác tên mẫu ("VF 8 All New").
    lines = lines_for(ctx, model, at)
    hint = args.line or (
        args.model if args.model and name_key(args.model) != name_key(model) else None
    )
    line = next((v.get("line_key") for v in versions if v["version_key"] == key), None) or (
        resolve_line(hint, lines) if hint else None
    )
    if args.line and line is None and lines:
        return need("line", result={"lines": sorted(lines.values())})
    if line:
        versions = [v for v in versions if v.get("line_key") == line]
    keys = {v["version_key"] for v in versions}
    selected_specs = [
        r
        for r in facts(ctx, "specs", at)
        if r["model"] == model
        and r["version_key"] in (None, key)
        and (not args.attributes or r["attribute"] in args.attributes)
    ]
    # Override cấp mẫu chỉ với đúng thuộc tính/variant/chu trình có cấp phiên bản.
    specific = {
        (r["attribute"], r["variant"], r["test_cycle"])
        for r in selected_specs
        if key and r["version_key"] == key
    }
    selected_specs = [
        r
        for r in selected_specs
        if r["version_key"] is not None
        or (r["attribute"], r["variant"], r["test_cycle"]) not in specific
    ]
    grouped = {}
    for row in selected_specs:
        grouped.setdefault((row["attribute"], row["variant"], row["test_cycle"]), []).append(row)
    output_specs = []
    for (attribute, variant, cycle), values in sorted(grouped.items(), key=lambda x: str(x[0])):
        distinct = {
            json.dumps([r["value_num"], r["value_text"], r["value_list"], r["unit"]], default=str)
            for r in values
        }
        items = [
            {
                "value": r["value_num"]
                if r["value_num"] is not None
                else (r["value_text"] if r["value_text"] is not None else r["value_list"]),
                "unit": r["unit"],
                "ref": source(ctx, r, "specs").ref,
            }
            for r in values
        ]
        output_specs.append(
            {
                "attribute": attribute,
                "variant": variant,
                "test_cycle": cycle,
                "level": "version" if values[0]["version_key"] else "model",
                "from_image": any(r["from_image"] for r in values),
                "conflict": items if len(distinct) > 1 else None,
                "values": items if len(distinct) == 1 else [],
            }
        )
    output_prices, price_sources, missing, conflicts = {}, [], set(), False
    raw_prices = price_rows(ctx)
    for version_key in sorted({key} if key else keys):
        rows, status, needed = select_prices(
            [r for r in raw_prices if r["version_key"] == version_key], at, args.date_context
        )
        missing.update(needed)
        conflicts |= status == "conflict"
        price_sources.extend(sources(ctx, rows, "prices"))
        output_prices[version_key] = [
            {
                k: r[k]
                for k in (
                    "list_price_vnd",
                    "vat_included",
                    "valid_from",
                    "valid_to",
                    "date_basis",
                    "condition",
                    "choice_group",
                )
            }
            | {"ref": source(ctx, r, "prices").ref}
            for r in rows
        ]
    color_rows = [
        r
        for r in facts(ctx, "colors", at)
        if r["model"] == model and (line is None or r.get("line_key") in (None, line))
    ]
    output_colors = [
        {
            "line_key": r.get("line_key"),
            "color_group": r["color_group"],
            "color_name": r["color_name"],
            "hex": r["hex"],
            "surcharge_vnd": r["surcharge_vnd"],
            "ref": source(ctx, r, "colors").ref,
        }
        for r in color_rows
    ]
    if not selected_specs and not any(output_prices.values()) and not missing and not color_rows:
        return no_data("Không có thông số/giá/màu được duyệt cho mẫu hoặc phiên bản này")
    warnings = [
        "Chỉ so sánh quãng đường khi cùng test_cycle; chưa rõ chu trình thì không xếp hạng"
    ]
    if any(c["color_name"] is None for c in output_colors):
        warnings.append("Nguồn chỉ có mã màu/ảnh mẫu, không có tên màu; không tự đặt tên màu")
    if line is None and len(lines) > 1:
        warnings.append("Mẫu có nhiều đời xe; giá và màu tách theo line_key, không gộp")
    return ToolResult(
        status="need_info" if missing else "conflict" if conflicts and not selected_specs else "ok",
        result={
            "model": model,
            "line_key": line,
            "version_key": key,
            "versions": list(
                {
                    v["version_key"]: {
                        "version_key": v["version_key"],
                        "version_name": v["version_name"],
                        "line_key": v.get("line_key"),
                        "line_name": v.get("line_name"),
                    }
                    for v in versions
                }.values()
            ),
            "colors": output_colors,
            "specs": output_specs,
            "prices": output_prices,
            "price_conflict": conflicts,
            "missing_attributes": sorted(
                set(args.attributes) - {r["attribute"] for r in selected_specs}
            ),
        },
        missing_fields=sorted(missing),
        sources=sources(ctx, selected_specs, "specs")
        + price_sources
        + sources(ctx, color_rows, "colors"),
        warnings=warnings,
    )
