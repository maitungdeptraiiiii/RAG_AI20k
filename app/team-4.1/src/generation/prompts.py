"""Load prompt có version từ configs/prompts/*.vN.md, format context đánh số [n]."""

from __future__ import annotations

from src.core.config import load_prompt  # noqa: F401
from src.domain.documents import RetrievedChunk


def format_pages(page_start: int, page_end: int) -> str:
    """`trang X` hoặc `trang X-Y` (số trang PDF); dùng chung cho prompt và CLI."""
    return f"trang {page_start}" if page_end == page_start else f"trang {page_start}-{page_end}"


def format_context(context: list[RetrievedChunk]) -> str:
    """Context theo DATA-CONTRACT mục 5: `[n] (doc_id, trang X, A > B)` rồi text chunk."""
    blocks = []
    for n, r in enumerate(context, start=1):
        c = r.chunk
        where = [c.doc_id]
        if c.page_start is not None:
            where.append(format_pages(c.page_start, c.page_end))
        if c.section_path:
            where.append(" > ".join(c.section_path))
        blocks.append(f"[{n}] ({', '.join(where)})\n{c.text}")
    return "\n\n".join(blocks)
