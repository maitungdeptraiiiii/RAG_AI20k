"""Tra chunk gốc, không sinh câu trả lời và không indexing."""

from src.domain.documents import SearchFilter
from src.domain.tools import ToolResult, ToolSource
from src.tools.common import current_documents, no_data


class SearchDocs:
    def __init__(self, retrievers):
        self.retrievers = retrievers

    def run(self, args, ctx):
        ids = current_documents(ctx, args.as_of)
        if not ids:
            return no_data("Chưa có nguồn được duyệt trong snapshot tại ngày hỏi")
        requested = SearchFilter(
            doc_ids=sorted(ids),
            model=args.model,
            model_year=args.model_year,
            doc_type=args.doc_types,
            language=args.language,
            vehicle_group=args.vehicle_group,
        )
        # Metadata filter của request tiếp tục được giao với filter tool, không ghi đè.
        from src.retrieval.filters import allowed_doc_ids

        subset = allowed_doc_ids(requested, ctx.dataset.documents)
        requested = requested.model_copy(update={"doc_ids": sorted(subset or [])})
        retriever = self.retrievers(ctx.dataset, ctx.method, ctx.remaining())
        hits = retriever.search(args.query, min(args.top_k, ctx.top_k), requested)
        evidence, result, warnings = [], [], []
        for hit in hits:
            c = hit.chunk
            if c.doc_id not in ids:
                continue
            doc = ctx.dataset.documents[c.doc_id]
            generated = c.chunker == "figure_vlm"
            if generated:
                warnings.append("Mô tả hình do AI sinh, chưa xác minh; không dùng làm số liệu")
            if doc.get("effective_date") is None:
                warnings.append("Không rõ ngày hiệu lực; chỉ biết thời điểm thu thập")
            item = ToolSource(
                kind="chunk",
                ref=c.chunk_id,
                chunk_id=c.chunk_id,
                doc_id=c.doc_id,
                title=doc["title"],
                source_uri=doc["source_uri"],
                locator=f"trang {c.page_start}" if c.page_start else " > ".join(c.section_path),
                quote=c.text[:300],
                page_start=c.page_start,
                page_end=c.page_end,
                effective_date=doc.get("effective_date"),
                retrieved_at=doc.get("retrieved_at"),
                generated=generated,
            )
            evidence.append(item)
            ctx.chunks[c.chunk_id] = hit
            result.append(
                {
                    "rank": hit.rank,
                    "ref": c.chunk_id,
                    "text": c.text,
                    "score": hit.score,
                    "generated": generated,
                }
            )
        return ToolResult(
            status="ok" if result else "no_data",
            result={"hits": result},
            sources=evidence,
            warnings=sorted(set(warnings)),
        )
