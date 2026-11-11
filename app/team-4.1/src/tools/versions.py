"""Lịch sử trong snapshot được pin; không dùng ngày tải thay ngày hiệu lực đã biết."""

from src.domain.tools import ToolResult, ToolSource
from src.retrieval.filters import allowed_doc_ids
from src.tools.catalog import name_key
from src.tools.common import day, need, no_data, source


def document_versions(args, ctx):
    docs = ctx.dataset.documents
    if ctx.filters and docs:
        allowed = allowed_doc_ids(ctx.filters, docs)
        if allowed is not None:
            docs = {key: doc for key, doc in docs.items() if key in allowed}
    if args.version:
        key = name_key(args.version)
        matches = {
            row["version_key"]
            for row in ctx.dataset.facts.get("vehicle_versions", [])
            if row["doc_id"] in docs
            and key
            in {name_key(v) for v in (row["version_key"], row["version_name"], *row["aliases"])}
        }
        if len(matches) != 1:
            return need("version")
        version = next(iter(matches))
        rows = sorted(
            [
                r
                for r in ctx.dataset.facts.get("prices", [])
                if r["version_key"] == version and r["doc_id"] in docs
            ],
            key=lambda r: (day(r["valid_from"]), r["row_id"]),
        )
        result = [
            {
                k: row[k]
                for k in ("list_price_vnd", "valid_from", "valid_to", "date_basis", "condition")
            }
            | {"ref": source(ctx, row, "prices").ref}
            for row in rows
        ]
        return ToolResult(
            status="ok" if rows else "no_data",
            result={"version_key": version, "prices": result},
            sources=[source(ctx, row, "prices") for row in rows],
        )
    family = args.doc_family
    if not family and args.topic:
        terms = args.topic.casefold().split()
        candidates = {
            doc.get("doc_family")
            for doc in docs.values()
            if all(term in doc["title"].casefold() for term in terms)
        }
        candidates.discard(None)
        if len(candidates) == 1:
            family = candidates.pop()
        else:
            return need("doc_family", result={"families": sorted(candidates)})
    if not family:
        return need("doc_family")
    selected = sorted(
        [d for d in docs.values() if d.get("doc_family") == family],
        key=lambda d: (day(d.get("effective_date")) or day(d["retrieved_at"]), d["doc_id"]),
    )
    if not selected:
        return no_data("Không có lịch sử family trong snapshot này")
    versions, evidence = [], []
    for i, doc in enumerate(selected):
        effective = day(doc.get("effective_date"))
        future = [day(d.get("effective_date")) for d in selected[i + 1 :]]
        until = next(
            (d for d in future if d is not None and effective is not None and d > effective), None
        )
        ref = "document:" + doc["doc_id"]
        versions.append(
            {
                "doc_id": doc["doc_id"],
                "version": doc.get("version"),
                "effective_from": effective,
                "effective_until": until,
                "is_current": effective is not None
                and effective <= ctx.as_of
                and (until is None or ctx.as_of < until),
                "ref": ref,
            }
        )
        evidence.append(
            ToolSource(
                kind="table",
                ref=ref,
                doc_id=doc["doc_id"],
                title=doc["title"],
                source_uri=doc["source_uri"],
                locator="metadata phiên bản",
                quote=f"{doc['title']}; phiên bản {doc.get('version') or 'không ghi'}"[:300],
                effective_date=effective,
                retrieved_at=doc.get("retrieved_at"),
            )
        )
    return ToolResult(
        status="ok",
        result={"doc_family": family, "versions": versions},
        sources=evidence,
        warnings=["Ngày hiệu lực chưa biết được giữ null"],
    )
