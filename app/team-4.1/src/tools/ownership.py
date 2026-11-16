"""Bảo hành, bảo dưỡng: tính bằng code từ dòng đã duyệt; còn đọc ctx.dataset, chưa sang SQL."""

import calendar
from datetime import date

from src.domain.tools import ToolResult
from src.tools.catalog import name_key
from src.tools.common import (
    facts,
    model_for,
    need,
    no_data,
    source,
    sources,
)


def add_months(start: date, months: int) -> date:
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    month += 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def check_warranty(args, ctx):
    missing = [
        field
        for field in ("model", "purchase_date", "odometer_km", "component")
        if getattr(args, field) is None
    ]
    if missing:
        return need(*missing)
    at = args.as_of or ctx.as_of
    if args.purchase_date > at:
        return need("purchase_date", result={"reason": "Ngày bắt đầu không được sau ngày kiểm tra"})
    if args.activation_date and args.activation_date > at:
        return need("activation_date", result={"reason": "Ngày kích hoạt sau ngày kiểm tra"})
    model = model_for(args.model, ctx)
    if model is None:
        return need("model")
    rows = [r for r in facts(ctx, "warranty_rules", args.purchase_date) if r["model"] == model]
    if not rows:
        return no_data("Chưa có sổ/quy tắc bảo hành hiệu lực tại ngày mua")
    key = name_key(args.component)
    matched = [
        r
        for r in rows
        if key
        in {
            name_key(v)
            for v in (
                r["component_group"],
                *r["aliases"],
            )
        }
    ]
    if not matched:
        matched = [r for r in rows if r["component_group"] == "vehicle"]
    if not matched:
        return need(
            "component", result={"components": sorted({r["component_group"] for r in rows})}
        )
    limits = {
        (r["component_group"], r["max_months"], r["max_km"], r["limit_logic"], r["start_basis"])
        for r in matched
    }
    if len(limits) > 1:
        return ToolResult(
            status="conflict",
            result={
                "rules": [
                    {k: r[k] for k in ("component_group", "max_months", "max_km", "limit_logic")}
                    for r in matched
                ]
            },
            sources=sources(ctx, matched, "warranty_rules"),
        )
    rule = matched[0]
    start = args.activation_date if rule["start_basis"] == "activation_date" else args.purchase_date
    if start is None:
        return need("activation_date")
    expires = add_months(start, rule["max_months"]) if rule["max_months"] else None
    time_ok = expires is None or at <= expires
    km_ok = rule["max_km"] is None or args.odometer_km <= rule["max_km"]
    covered = (
        time_ok
        if rule["limit_logic"] == "months_only"
        else km_ok
        if rule["limit_logic"] == "km_only"
        else time_ok and km_ok
    )
    exclusions = [
        r
        for r in facts(ctx, "warranty_exclusions", args.purchase_date)
        if r["model"] == model and r["component_group"] in (None, rule["component_group"])
    ]
    return ToolResult(
        status="ok",
        result={
            "model": model,
            "purchase_date": args.purchase_date,
            "start_date": start,
            "odometer_km": args.odometer_km,
            "component_group": rule["component_group"],
            "coverage": "covered" if covered else "not_covered",
            "within_limits": covered,
            "expires_on": expires,
            "months_limit": rule["max_months"],
            "km_limit": rule["max_km"],
            "policy_doc_id": rule["doc_id"],
            "conditions_to_confirm": [
                {
                    "condition_key": r["condition_key"],
                    "clause_text": r["source_quote"],
                    "ref": source(ctx, r, "warranty_exclusions").ref,
                }
                for r in exclusions
            ],
        },
        sources=sources(ctx, matched, "warranty_rules")
        + sources(ctx, exclusions, "warranty_exclusions"),
        warnings=[
            "Kết quả kiểm tra giới hạn; điều kiện và hồ sơ cần nhân viên xác nhận, "
            "chưa phải phê duyệt"
        ],
    )


def maintenance_schedule(args, ctx):
    if args.model is None:
        return need("model")
    if args.odometer_km is None and args.months_in_use is None:
        return need("odometer_km", "months_in_use")
    model = model_for(args.model, ctx)
    if model is None:
        return need("model")
    rows = [r for r in facts(ctx, "maintenance_items") if r["model"] == model]
    if not rows:
        return no_data("Chưa có lịch bảo dưỡng được duyệt cho mẫu này")
    notes = [r for r in rows if r["action"] == "note"]
    groups = {}
    for row in rows:
        if row["action"] != "note":
            groups.setdefault((row["milestone_km"], row["milestone_months"]), []).append(row)
    ordered = sorted(
        groups,
        key=lambda p: (
            p[0] if p[0] is not None else float("inf"),
            p[1] if p[1] is not None else float("inf"),
        ),
    )
    reached, pending, due_now, ambiguous = [], [], [], []
    for km, months in ordered:
        dimensions = [(args.odometer_km, km), (args.months_in_use, months)]
        known = [
            (actual, mark) for actual, mark in dimensions if actual is not None and mark is not None
        ]
        missing_dimension = any(actual is None and mark is not None for actual, mark in dimensions)
        if any(actual >= mark for actual, mark in known):
            reached.append((km, months))
            if any(actual == mark for actual, mark in known):
                due_now.append((km, months))
        elif known:
            pending.append((km, months))
            if missing_dimension:
                ambiguous.append((km, months))
        else:
            ambiguous.append((km, months))
    target = pending[0] if pending else None
    chosen = groups[target] if target else []

    def items(values):
        return [
            {
                "item": r["item"],
                "raw_value": r["raw_value"],
                "ref": source(ctx, r, "maintenance_items").ref,
            }
            for r in values
        ]

    def milestone(pair):
        return {"milestone_km": pair[0], "milestone_months": pair[1]} if pair else None

    result = {
        "model": model,
        "next": milestone(target),
        "replace": items([r for r in chosen if r["action"] == "replace"]),
        "inspect": items([r for r in chosen if r["action"] == "inspect"]),
        "notes": items(notes),
        "last_reached": milestone(reached[-1] if reached else None),
        "due_now": [milestone(pair) | {"items": items(groups[pair])} for pair in due_now],
        "partial": bool(ambiguous),
    }
    return ToolResult(
        status="ok" if target or due_now else "need_info" if ambiguous else "no_data",
        result=result,
        sources=sources(ctx, rows, "maintenance_items"),
        missing_fields=(["months_in_use"] if args.months_in_use is None else ["odometer_km"])
        if ambiguous
        else [],
        warnings=[
            "Không biết lịch sử bảo dưỡng nên không kết luận quá hạn",
            *(["Thiếu một chiều km/tháng; mốc dựa trên dữ kiện hiện có"] if ambiguous else []),
            *(
                ["Đã tới/vượt mốc cuối; không ngoại suy ngoài lịch chính thức"]
                if target is None and not due_now and not ambiguous
                else []
            ),
        ],
    )
