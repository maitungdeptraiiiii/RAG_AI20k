"""Ghép citation vào câu trả lời, báo thiếu bằng chứng (DATA-CONTRACT mục 5)."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from src.domain.citations import QUOTE_MAX_CHARS, Behavior, Citation
from src.domain.documents import RetrievedChunk

logger = logging.getLogger(__name__)

MARKER = re.compile(r"\[(\d+)\]")
NO_EVIDENCE = "Tài liệu hiện có không đủ bằng chứng để trả lời câu hỏi này."
_PREFIXES: dict[str, Behavior] = {"CLARIFY:": "clarify", "ABSTAIN:": "abstain"}


def parse_answer(
    text: str, context: list[RetrievedChunk], documents: Mapping[str, Mapping]
) -> tuple[Behavior, str, list[Citation]]:
    """Output LLM → (behavior, answer, citations).

    `documents`: doc_id → thông tin nguồn (`title`, `source_uri`) từ snapshot; thiếu thì
    title = doc_id. Marker [n] ngoài 1..len(context) bị bỏ khỏi answer và ghi warning.
    """
    answer = text.strip()
    behavior: Behavior = "answer"
    for prefix, kind in _PREFIXES.items():
        if answer.startswith(prefix):
            behavior, answer = kind, answer[len(prefix) :].strip()
            break

    valid: dict[int, None] = {}  # Giữ thứ tự xuất hiện, không trùng
    invalid: set[int] = set()

    def keep(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if 1 <= n <= len(context):
            valid.setdefault(n)
            return m.group(0)
        invalid.add(n)
        return ""

    answer = MARKER.sub(keep, answer).strip()
    if invalid:
        logger.warning("bỏ marker ngoài khoảng 1..%d: %s", len(context), sorted(invalid))

    citations: list[Citation] = []
    for n in valid:
        chunk = context[n - 1].chunk
        source = documents.get(chunk.doc_id, {})
        citations.append(
            Citation(
                marker=n,
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                title=source.get("title", chunk.doc_id),
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                section_path=chunk.section_path,
                quote=chunk.text[:QUOTE_MAX_CHARS],
                source_uri=source.get("source_uri", ""),
            )
        )

    if behavior == "answer" and not citations:
        # Câu trả lời không có bằng chứng thì không đưa cho người dùng; giữ trong log để phân tích
        logger.warning("answer không có citation hợp lệ, chuyển abstain: %.200s", answer)
        return "abstain", NO_EVIDENCE, []
    return behavior, answer, citations
