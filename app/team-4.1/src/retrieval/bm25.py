"""Truy vấn BM25."""

from __future__ import annotations

import logging

from src.domain.documents import RetrievalMethod, RetrievedChunk, SearchFilter
from src.indexing.bm25 import BM25Index

logger = logging.getLogger(__name__)

# Tuần 1 chỉ hỗ trợ doc_ids; các trường còn lại của SearchFilter dùng từ tuần 3
_UNSUPPORTED_FILTERS = ("doc_type", "model", "model_year", "language")


class BM25Retriever:
    """Implement `Retriever`: lọc, xếp hạng và cắt top_k trên điểm của `BM25Index`."""

    method: RetrievalMethod = "bm25"

    def __init__(self, index: BM25Index) -> None:
        self._index = index

    def search(
        self, query: str, top_k: int = 5, filters: SearchFilter | None = None
    ) -> list[RetrievedChunk]:
        if top_k <= 0:
            return []

        scored = self._index.get_scores(query)

        if filters is not None:
            ignored = [f for f in _UNSUPPORTED_FILTERS if getattr(filters, f) is not None]
            if ignored:
                logger.warning("BM25 chưa hỗ trợ filter %s, bỏ qua", ignored)
            if filters.doc_ids is not None:
                # doc_ids=[] nghĩa là không cho tìm trong tài liệu nào → kết quả rỗng
                allowed = set(filters.doc_ids)
                scored = [(c, s) for c, s in scored if c.doc_id in allowed]

        # Chunk điểm 0 không trùng token nào với query; query rỗng cũng rơi vào đây
        ranked = sorted(
            ((c, s) for c, s in scored if s > 0),
            key=lambda x: (-x[1], x[0].chunk_id),
        )
        return [
            RetrievedChunk(chunk=c, rank=rank, score=s, method=self.method)
            for rank, (c, s) in enumerate(ranked[:top_k], start=1)
        ]
