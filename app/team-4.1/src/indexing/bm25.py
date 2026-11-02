"""BM25 index trong RAM, build lại từ bảng `chunks` khi khởi động hoặc sau mỗi lần ingest."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from src.domain.documents import Chunk
from src.retrieval.tokenize import tokenize


@dataclass(frozen=True)
class _Snapshot:
    chunks: tuple[Chunk, ...]
    bm25: BM25Okapi | None  # None khi chưa có chunk nào có token


class BM25Index:
    """Implement `Indexer` cho phía BM25.

    Mỗi lần build tạo snapshot mới rồi mới gán vào `self._snap`, nên request đang search
    vẫn đọc snapshot cũ trọn vẹn, không thấy index build dở.
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._snap = _Snapshot(chunks=(), bm25=None)

    def __len__(self) -> int:
        return len(self._snap.chunks)

    @property
    def chunks(self) -> tuple[Chunk, ...]:
        return self._snap.chunks

    def rebuild(self, chunks: Iterable[Chunk]) -> None:
        """Thay toàn bộ index. Gọi sau mỗi lần ingest với `DocumentStore.list_chunks()`."""
        by_id = {c.chunk_id: c for c in chunks}
        self._snap = self._build(by_id.values())

    def index(self, chunks: list[Chunk]) -> None:
        """Upsert theo `chunk_id` rồi build lại."""
        by_id = {c.chunk_id: c for c in self._snap.chunks}
        by_id.update((c.chunk_id, c) for c in chunks)
        self._snap = self._build(by_id.values())

    def delete_doc(self, doc_id: str) -> None:
        self._snap = self._build(c for c in self._snap.chunks if c.doc_id != doc_id)

    def get_scores(self, query: str) -> list[tuple[Chunk, float]]:
        """Điểm BM25 của mọi chunk, theo thứ tự `chunk_id`. Lọc và xếp hạng là việc của retriever."""
        snap = self._snap
        if snap.bm25 is None:
            return [(c, 0.0) for c in snap.chunks]
        tokens = tokenize(query)
        if not tokens:
            return [(c, 0.0) for c in snap.chunks]
        scores = snap.bm25.get_scores(tokens)
        return [(c, float(s)) for c, s in zip(snap.chunks, scores, strict=True)]

    def idf(self, token: str) -> float:
        """IDF của một token đã tokenize, 0.0 nếu không có trong corpus. Dùng để debug điểm."""
        bm25 = self._snap.bm25
        return 0.0 if bm25 is None else float(bm25.idf.get(token, 0.0))

    def _build(self, chunks: Iterable[Chunk]) -> _Snapshot:
        ordered = tuple(sorted(chunks, key=lambda c: c.chunk_id))
        corpus = [tokenize(c.text) for c in ordered]
        # BM25Okapi chia cho độ dài trung bình: corpus rỗng hoặc toàn chunk không token sẽ lỗi.
        if not any(corpus):
            return _Snapshot(chunks=ordered, bm25=None)
        return _Snapshot(chunks=ordered, bm25=BM25Okapi(corpus, k1=self.k1, b=self.b))
