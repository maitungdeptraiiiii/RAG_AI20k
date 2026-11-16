"""Ưu đãi và mô tả nội/ngoại thất theo đời xe: tra đúng bảng, không tìm gần đúng."""

from src.domain.tools import ToolResult
from src.tools.common import day, facts, model_and_line, no_data, source, sources

DESCRIBED = ["exterior", "interior", "safety", "performance"]
DEALER_NOTE = "Mô tả theo trang đại lý; trang bị có thể khác theo phiên bản."


def _in_line(row, line):
    # line None = mọi đời; dòng không gắn đời (line_key None) áp dụng cho mọi đời của mẫu.
    return line is None or row["line_key"] in (None, line)


def _line_name(key, lines, model):
    return lines.get(key, model) if key else model


def get_promotions(args, ctx):
    at = args.as_of or ctx.as_of
    resolved = model_and_line(args, ctx, at)
    if isinstance(resolved, ToolResult):
        return resolved
    model, line, lines = resolved
    rows = [
        r
        for r in facts(ctx, "promotions", at)
        if r["model"] == model
        and _in_line(r, line)
        and day(r["valid_from"]) <= at
        and (r["valid_to"] is None or day(r["valid_to"]) >= at)
    ]
    if not rows:
        return no_data(f"Không có ưu đãi được ghi nhận cho {lines.get(line, model)} tại {at}")
    grouped = {}
    for r in rows:
        grouped.setdefault(r["line_key"], []).append(
            {
                "title": r["title"],
                "benefit_type": r["benefit_type"],
                "percent": r["percent"],
                "amount_vnd": r["amount_vnd"],
                "up_to": r["up_to"],
                "eligibility": r["eligibility"] or None,
                "valid_from": r["valid_from"],
                "valid_to": r["valid_to"],
                "ref": source(ctx, r, "promotions").ref,
            }
        )
    warnings = [
        "Không tự trừ ưu đãi vào giá: 'giảm tới' là mức tối đa và ưu đãi phụ thuộc điều kiện",
    ]
    if any(r["valid_to"] is None for r in rows):
        warnings.append(
            "Nguồn không ghi hạn kết thúc: có thể là ưu đãi dài hạn, "
            "cần xác nhận với đại lý trước khi chốt"
        )
    if line is None and len(grouped) > 1:
        warnings.append("Mẫu có nhiều đời xe; ưu đãi tách theo từng đời, không gộp")
    return ToolResult(
        status="ok",
        result={
            "model": model,
            "line_key": line,
            "lines": [
                {"line_key": k, "line_name": _line_name(k, lines, model), "promotions": items}
                for k, items in grouped.items()
            ],
        },
        sources=sources(ctx, rows, "promotions"),
        warnings=warnings,
    )


def get_vehicle_features(args, ctx):
    resolved = model_and_line(args, ctx, ctx.as_of)
    if isinstance(resolved, ToolResult):
        return resolved
    model, line, lines = resolved
    wanted = list(args.sections) or DESCRIBED
    rows = [
        r
        for r in facts(ctx, "vehicle_sections", ctx.as_of)
        if r["model"] == model and _in_line(r, line)
    ]
    if not rows:
        return no_data(f"Chưa có mô tả nội/ngoại thất cho {lines.get(line, model)}")
    warnings = [DEALER_NOTE]
    output, cited = [], []
    for key in dict.fromkeys(r["line_key"] for r in rows):
        own = [r for r in rows if r["line_key"] == key]
        chosen = [r for r in own if r["section"] in wanted]
        name = _line_name(key, lines, model)
        if not chosen and "overview" not in wanted:
            # Trang chỉ có mục tổng quan (vd. dòng Green): trả tổng quan thay vì báo không có.
            chosen = [r for r in own if r["section"] == "overview"]
            if chosen:
                warnings.append(f"{name}: chỉ có mục tổng quan, chưa tách nội/ngoại thất")
        sections = {}
        for section in dict.fromkeys(r["section"] for r in chosen):
            part = sorted((r for r in chosen if r["section"] == section), key=lambda r: r["seq"])
            # Một nguồn cho cả mục: trả nguyên mục, cite theo mục, giữ payload gọn.
            sections[section] = {
                "ref": source(ctx, part[0], "vehicle_sections").ref,
                "paragraphs": [r["text"] for r in part],
            }
            cited.append(part[0])
        output.append({"line_key": key, "line_name": name, "sections": sections})
    if not cited:
        return no_data(f"{lines.get(line, model)} chưa có mục: {', '.join(wanted)}")
    if line is None and len(output) > 1:
        warnings.append("Mẫu có nhiều đời xe; mô tả tách theo từng đời, không gộp")
    return ToolResult(
        status="ok",
        result={"model": model, "line_key": line, "lines": output},
        sources=sources(ctx, cited, "vehicle_sections"),
        warnings=warnings,
    )
