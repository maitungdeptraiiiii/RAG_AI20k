"""Chuẩn hóa bằng chứng và tên xe; dùng chung cho tool đọc.

`facts()`/`source()` đọc từ `ctx.dataset` (tool cũ có `needs_dataset`). Tool bảng mới đọc SQL qua
`ctx.queries` và dựng nguồn bằng `row_source()` từ cột `doc_*` của dòng truy vấn.
"""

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


def row_source(row: dict, kind: str) -> ToolSource:
    """Nguồn của một dòng SQL (`VehicleQueries`): thông tin tài liệu nằm ở cột `doc_*`."""
    return ToolSource(
        kind="table",
        ref=f"table:{kind}/{row['row_id']}",
        doc_id=row["doc_id"],
        title=row.get("doc_title") or row["doc_id"],
        source_uri=row.get("doc_source_uri") or "",
        locator=row["source_locator"],
        quote=row["source_quote"][:300],
        effective_date=day(row.get("valid_from")) or day(row.get("doc_effective_date")),
        valid_to=day(row.get("valid_to")),
        retrieved_at=row.get("doc_retrieved_at"),
    )


def in_scope(rows: list[dict], ctx: ToolContext) -> list[dict]:
    """Giữ dòng thuộc `doc_ids` của bộ lọc request (vd. /tools có filters); tool không nới rộng."""
    if ctx.filters is None or ctx.filters.doc_ids is None:
        return rows
    allowed = set(ctx.filters.doc_ids)
    return [r for r in rows if r["doc_id"] in allowed]


def row_sources(rows, kind) -> list[ToolSource]:
    return list({s.ref: s for s in (row_source(row, kind) for row in rows)}.values())


def need(*fields: str, result=None) -> ToolResult:
    return ToolResult(status="need_info", missing_fields=list(fields), result=result or {})


def no_data(message: str) -> ToolResult:
    return ToolResult(status="no_data", warnings=[message])


def catalog_of(ctx: ToolContext) -> list[dict]:
    return ctx.catalog or (ctx.dataset.catalog if ctx.dataset else [])


def model_for(value: str | None, ctx: ToolContext):
    """Tên mẫu chuẩn trong catalog của snapshot; ngoài bộ lọc xe của request thì None."""
    if not value:
        return None
    catalog = catalog_of(ctx)
    resolved = resolve_model(value, catalog)
    if ctx.filters and ctx.filters.model:
        scope = resolve_model(ctx.filters.model, catalog) or ctx.filters.model
        if resolved and name_key(scope) != name_key(resolved):
            return None
    return resolved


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


