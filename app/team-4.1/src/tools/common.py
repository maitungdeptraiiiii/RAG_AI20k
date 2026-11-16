"""Chọn nguồn hiện hành và chuẩn hóa bằng chứng; dùng chung cho tool đọc."""

from datetime import date, datetime

from src.domain.tools import ToolContext, ToolResult, ToolSource
from src.retrieval.filters import allowed_doc_ids
from src.tools.catalog import name_key, resolve_model


def day(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def current_documents(ctx: ToolContext, at: date | None = None) -> set[str]:
    at = at or ctx.as_of
    docs = ctx.dataset.documents
    allowed = allowed_doc_ids(ctx.filters, docs) if ctx.filters and docs else None
    grouped: dict[str, list[tuple[date, str]]] = {}
    for doc_id, doc in docs.items():
        if allowed is not None and doc_id not in allowed:
            continue
        effective = day(doc.get("effective_date")) or day(doc.get("retrieved_at"))
        if effective is not None and effective <= at:
            grouped.setdefault(doc.get("doc_family") or doc_id, []).append((effective, doc_id))
    result = set()
    for rows in grouped.values():
        newest = max(d for d, _ in rows)
        result.update(doc_id for d, doc_id in rows if d == newest)
    return result


def facts(ctx: ToolContext, kind: str, at: date | None = None) -> list[dict]:
    docs = current_documents(ctx, at)
    return [row for row in ctx.dataset.facts.get(kind, []) if row["doc_id"] in docs]


def price_rows(ctx: ToolContext) -> list[dict]:
    """Giá có hiệu lực theo từng dòng; giữ lịch sử để xét ngày cọc/hóa đơn."""
    docs = ctx.dataset.documents
    if not docs:
        return []
    allowed = allowed_doc_ids(ctx.filters, docs) if ctx.filters else None
    return [
        row
        for row in ctx.dataset.facts.get("prices", [])
        if row["doc_id"] in docs and (allowed is None or row["doc_id"] in allowed)
    ]


def source(ctx: ToolContext, row: dict, kind: str) -> ToolSource:
    doc = ctx.dataset.documents[row["doc_id"]]
    return ToolSource(
        kind="table",
        ref=f"table:{kind}/{row['row_id']}",
        doc_id=row["doc_id"],
        title=doc["title"],
        source_uri=doc["source_uri"],
        locator=row["source_locator"],
        quote=row["source_quote"][:300],
        effective_date=day(row.get("valid_from")) or day(doc.get("effective_date")),
        valid_to=day(row.get("valid_to")),
        retrieved_at=doc.get("retrieved_at"),
    )


def sources(ctx, rows, kind):
    return list({s.ref: s for s in (source(ctx, row, kind) for row in rows)}.values())


def need(*fields: str, result=None) -> ToolResult:
    return ToolResult(status="need_info", missing_fields=list(fields), result=result or {})


def no_data(message: str) -> ToolResult:
    return ToolResult(status="no_data", warnings=[message])


def model_for(value: str | None, ctx: ToolContext):
    if not value:
        return None
    resolved = resolve_model(value, ctx.dataset.catalog)
    if ctx.filters and ctx.filters.model:
        scope = resolve_model(ctx.filters.model, ctx.dataset.catalog) or ctx.filters.model
        if resolved and name_key(scope) != name_key(resolved):
            return None
    return resolved


def resolve_version(value: str, ctx: ToolContext, at=None) -> tuple[str, str] | None:
    key = name_key(value)
    matches = {
        (row["model"], row["version_key"])
        for row in facts(ctx, "vehicle_versions", at)
        if key
        in {
            name_key(v)
            for v in (
                row["version_key"],
                row["version_name"],
                f"{row['model']} {row['version_name']}",
                *row["aliases"],
            )
        }
    }
    return next(iter(matches)) if len(matches) == 1 else None


def lines_for(ctx: ToolContext, model: str, at=None) -> dict[str, str]:
    """line_key → line_name của mẫu xe (đời xe), lấy từ phiên bản hiện hành."""
    return {
        row["line_key"]: row["line_name"]
        for row in facts(ctx, "vehicle_versions", at)
        if row["model"] == model and row.get("line_key")
    }


def resolve_line(value: str, lines: dict[str, str]) -> str | None:
    """Khớp đúng line_key/line_name, hoặc đuôi tên duy nhất ("All New" → "VF 8 All New")."""
    key = name_key(value)
    if not key:
        return None
    exact = [k for k, n in lines.items() if key in (name_key(k), name_key(n))]
    if exact:
        return exact[0] if len(exact) == 1 else None
    tail = [k for k, n in lines.items() if name_key(n).endswith(key)]
    return tail[0] if len(tail) == 1 else None


def model_from_line(value: str | None, ctx: ToolContext, at=None) -> str | None:
    """Tên đời xe đúng một mẫu ("VF 5 All New") → mẫu, khi catalog chưa có alias đó."""
    if not value:
        return None
    key = name_key(value)
    models = {
        row["model"]
        for row in facts(ctx, "vehicle_versions", at)
        if row.get("line_name") and key in (name_key(row["line_name"]), name_key(row["line_key"]))
    }
    return model_for(next(iter(models)), ctx) if len(models) == 1 else None


def model_and_line(args, ctx: ToolContext, at):
    """(model, line_key | None, lines) hoặc ToolResult need_info.

    Chỉ suy đời từ chính tên mẫu khi người dùng gõ khác tên mẫu ("VF 8 All New" ≠ "VF 8"):
    "VF 8" vừa là tên mẫu vừa là tên đời cũ nên không tự chọn đời.
    """
    model = model_for(args.model, ctx) or model_from_line(args.model, ctx, at)
    if model is None:
        return need("model", result={"models": [v["model"] for v in ctx.dataset.catalog]})
    lines = lines_for(ctx, model, at)
    hint = args.line or (args.model if name_key(args.model) != name_key(model) else None)
    line = resolve_line(hint, lines) if hint else None
    if args.line and line is None and lines:
        return need("line", result={"lines": sorted(lines.values())})
    return model, line, lines
