"""Gom và kiểm tra dữ liệu nghiệp vụ theo mẫu xe cho trang quản lý (chỉ đọc, không đụng DB)."""

from __future__ import annotations

from datetime import date

MODEL_KINDS = (
    "specs",
    "warranty_rules",
    "warranty_exclusions",
    "maintenance_items",
    "colors",
    "promotions",
    "vehicle_sections",
)
DESCRIBED = {"exterior", "interior", "safety", "performance"}
SEVERITIES = ("error", "warning", "info")


def _rows(facts: dict, kind: str, model: str) -> list[dict]:
    return [r for r in facts.get(kind, []) if r["model"] == model]


def _current(row: dict, today: date) -> bool:
    return row["valid_from"] <= today and (row["valid_to"] is None or row["valid_to"] >= today)


def _versions(facts: dict, model: str) -> dict[str, dict]:
    # Cùng version_key có thể nằm ở nhiều batch (vd. brochure + trang giá): gộp thành một phiên bản.
    versions = {}
    for row in _rows(facts, "vehicle_versions", model):
        versions.setdefault(row["version_key"], row)
    return versions


def _lines(versions: dict[str, dict]) -> list[dict]:
    lines = {v["line_key"]: v["line_name"] for v in versions.values() if v.get("line_key")}
    return [{"line_key": k, "line_name": n} for k, n in lines.items()]


def _prices(facts: dict, keys) -> list[dict]:
    # prices không có cột model: chỉ nối qua version_key của chính mẫu xe này.
    return [r for r in facts.get("prices", []) if r["version_key"] in keys]


def _issue(code: str, severity: str, message: str, version_key: str | None = None) -> dict:
    return {"code": code, "severity": severity, "message": message, "version_key": version_key}


def checks(model: str, facts: dict, today: date) -> list[dict]:
    versions = _versions(facts, model)
    prices = _prices(facts, versions)
    result = []
    if not versions:
        result.append(_issue("missing_versions", "warning", "Xe chưa có dữ liệu phiên bản"))
    if not prices:
        result.append(_issue("missing_prices", "warning", "Xe chưa có dữ liệu giá"))
    for code, kind, label in (
        ("missing_specs", "specs", "thông số"),
        ("missing_warranty", "warranty_rules", "bảo hành"),
        ("missing_maintenance", "maintenance_items", "bảo dưỡng"),
        ("missing_colors", "colors", "màu"),
        ("missing_promotions", "promotions", "khuyến mại"),
    ):
        if not _rows(facts, kind, model):
            result.append(_issue(code, "warning", f"Xe chưa có dữ liệu {label}"))

    for key in versions:
        rows = [r for r in prices if r["version_key"] == key]
        if not rows:
            result.append(_issue("version_without_price", "error", f"{key}: chưa có giá", key))
        elif not any(_current(r, today) for r in rows):
            result.append(
                _issue(
                    "version_without_current_price",
                    "warning",
                    f"{key}: không có giá hiệu lực hôm nay",
                    key,
                )
            )

    current = {}
    for row in prices:
        if _current(row, today):
            group = (row["version_key"], row["choice_group"], row["condition"])
            current.setdefault(group, []).append(row)
        if row["vat_included"] is None:
            result.append(_issue("vat_unknown", "info", "Giá chưa rõ VAT", row["version_key"]))
    for (key, _, _), rows in current.items():
        if len(rows) > 1:
            result.append(
                _issue(
                    "price_overlap",
                    "error",
                    f"{key}: {len(rows)} giá cùng hiệu lực cho cùng điều kiện",
                    key,
                )
            )

    specs = {}
    for row in _rows(facts, "specs", model):
        group = (row["version_key"], row["attribute"], row["variant"], row["test_cycle"])
        specs.setdefault(group, set()).add(row["raw_value"])
    for (key, attribute, _, _), values in specs.items():
        if len(values) > 1:
            result.append(
                _issue(
                    "spec_conflict",
                    "error",
                    f"Mâu thuẫn thông số {attribute}: {' / '.join(sorted(values))}",
                    key,
                )
            )

    sections = {r["section"] for r in _rows(facts, "vehicle_sections", model)}
    if not sections:
        result.append(_issue("missing_sections", "warning", "Xe chưa có mô tả nội/ngoại thất"))
    elif not sections & DESCRIBED:
        result.append(
            _issue("overview_only", "info", "Chỉ có mục tổng quan, chưa tách riêng nội/ngoại thất")
        )
    unnamed = [r for r in _rows(facts, "colors", model) if not r["color_name"]]
    if unnamed:
        result.append(
            _issue(
                "color_unnamed",
                "info",
                f"{len(unnamed)} màu chưa có tên (nguồn chỉ có mã hex/ảnh mẫu)",
            )
        )
    promotions = _rows(facts, "promotions", model)
    open_ended = [r for r in promotions if r["valid_to"] is None]
    if open_ended:
        result.append(
            _issue(
                "promotion_no_end_date",
                "warning",
                f"{len(open_ended)} ưu đãi không ghi hạn kết thúc: có thể là ưu đãi dài hạn, "
                "xác nhận với đại lý trước khi báo khách",
            )
        )
    for row in promotions:
        if row["benefit_type"] == "other":
            result.append(
                _issue(
                    "promotion_unclassified",
                    "warning",
                    f"Ưu đãi chưa phân loại: {row['title']}",
                    row["version_key"],
                )
            )

    groups = (list(versions.values()), prices, *(_rows(facts, k, model) for k in MODEL_KINDS))
    image_rows = [r for rows in groups for r in rows if r["from_image"]]
    for row in image_rows:
        result.append(
            _issue(
                "from_image",
                "info",
                "Dòng đọc từ ảnh, cần soát lại bằng mắt",
                row.get("version_key"),
            )
        )
    return result


def overview(catalog: list[dict], facts: dict, today: date) -> list[dict]:
    output = []
    for vehicle in catalog:
        model = vehicle["model"]
        versions = _versions(facts, model)
        prices = _prices(facts, versions)
        issues = checks(model, facts, today)
        counts = {k: len(_rows(facts, k, model)) for k in MODEL_KINDS}
        output.append(
            {
                "model": model,
                "group": vehicle["group"],
                "aliases": vehicle["aliases"],
                "lines": _lines(versions),
                "counts": {"vehicle_versions": len(versions), "prices": len(prices), **counts},
                "lowest_current_price_vnd": min(
                    (r["list_price_vnd"] for r in prices if _current(r, today)), default=None
                ),
                "issues": {s: sum(i["severity"] == s for i in issues) for s in SEVERITIES},
            }
        )
    return output


def detail(model: str, catalog: list[dict], facts: dict, today: date) -> dict | None:
    vehicle = next((v for v in catalog if v["model"] == model), None)
    if vehicle is None:
        return None
    versions = _versions(facts, model)
    prices = _prices(facts, versions)
    return {
        "vehicle": {k: vehicle[k] for k in ("model", "group", "aliases")},
        "lines": _lines(versions),
        "versions": [
            dict(
                version,
                prices=[
                    dict(p, is_current=_current(p, today))
                    for p in prices
                    if p["version_key"] == key
                ],
            )
            for key, version in versions.items()
        ],
        **{k: _rows(facts, k, model) for k in MODEL_KINDS},
        "promotions": [
            dict(p, is_current=_current(p, today)) for p in _rows(facts, "promotions", model)
        ],
        "checks": checks(model, facts, today),
    }
