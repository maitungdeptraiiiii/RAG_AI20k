"""Load prompt có version từ configs/prompts/*.vN.md, format context đánh số [n]."""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.documents import RetrievedChunk

_HEADER_COMMENT = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


def load_prompt(path: Path) -> tuple[str, str]:
    """Trả (version, template). version = tên file bỏ đuôi (`answer.v2`).

    Bỏ comment HTML đầu file: đó là ghi chú cho người sửa prompt, không gửi cho LLM.
    """
    text = path.read_text(encoding="utf-8")
    return path.stem, _HEADER_COMMENT.sub("", text, count=1)


def format_context(context: list[RetrievedChunk]) -> str:
    """Context theo DATA-CONTRACT mục 5: `[n] (doc_id, trang X, A > B)` rồi text chunk."""
    blocks = []
    for n, r in enumerate(context, start=1):
        c = r.chunk
        where = [c.doc_id]
        if c.page_start is not None:
            pages = f"trang {c.page_start}"
            if c.page_end != c.page_start:
                pages += f"-{c.page_end}"
            where.append(pages)
        if c.section_path:
            where.append(" > ".join(c.section_path))
        blocks.append(f"[{n}] ({', '.join(where)})\n{c.text}")
    return "\n\n".join(blocks)
