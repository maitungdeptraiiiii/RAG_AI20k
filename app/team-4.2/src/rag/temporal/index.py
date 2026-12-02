"""Chỉ mục cho kho luật có phiên bản: chỉ dense, vector khóa theo nội dung (`content_key`) nên phiên bản khác nhau của
cùng một đoạn chữ dùng chung một vector; mỗi runtime giữ ánh xạ khóa -> chunk_id của riêng nó. Lọc theo khoảng hiệu
lực TRƯỚC khi xếp hạng (chấm điểm toàn bộ, mở khóa thành chunk_id có hiệu lực giao khoảng mốc).
Chỉ nạp luật gốc: bỏ VBHN và văn bản chỉ để sửa đổi (nội dung của chúng đã được áp vào luật gốc)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from collections.abc import Callable
from typing import Any, NamedTuple

from rag.index.content_key import content_key
from rag.index.vector_index import VectorIndex
from rag.legal.chunks import VersionedChunk, export_chunks
from rag.legal.store import LegalStore
from rag.legal.structure import parse_structure
from rag.schema import Chunk, Hit
from rag.temporal.status import is_amendment_only

class _State(NamedTuple):
    """Toàn bộ chỉ mục của một lần build; đổi nguyên khối để search đồng thời luôn thấy một trạng thái nhất quán."""
    chunks: dict[str, VersionedChunk]
    builds: dict[str, str]          # document_key -> build_id đã nạp
    skipped: frozenset[str]         # văn bản chỉ để sửa đổi
    dense: VectorIndex | None
    rows: dict[str, Chunk]          # chunk_id -> Chunk (text cho reranker / gộp theo Điều của HybridRetriever)
    by_key: dict[str, tuple[str, ...]]   # khóa nội dung -> các chunk_id của riêng runtime này


class ValidityFilteredArm:
    """Bọc một arm (BM25 / Dense): chấm TOÀN BỘ chunk rồi chỉ giữ chunk có hiệu lực giao khoảng mốc, đánh lại rank.
    Nhờ vậy RRF, HyDE, rerank phía sau chỉ thấy ứng viên hợp lệ (lọc trước khi xếp hạng)."""

    def __init__(self, inner: Any, allowed: set[str], arm: str) -> None:
        self.inner, self.allowed, self.arm = inner, allowed, arm
        self.embedder = getattr(inner, "embedder", None)

    def build(self, chunks) -> None:            # chỉ mục do VersionedIndex.build dựng
        return None

    def __len__(self) -> int:
        return len(self.allowed)

    def search(self, query: str, k: int) -> list[Hit]:
        if not self.allowed or len(self.inner) == 0:
            return []
        hits = [h for h in self.inner.search(query, len(self.inner)) if h.chunk_id in self.allowed][:k]
        return [Hit(h.chunk_id, h.score, i, self.arm) for i, h in enumerate(hits, start=1)]


class KeyExpandingArm:
    """Arm dense của chỉ mục luật: `inner` trả Hit theo khóa nội dung; chấm toàn bộ, mở mỗi khóa thành các chunk_id
    thuộc `by_key` và nằm trong `allowed` (cùng điểm), rồi đánh lại rank."""

    def __init__(self, inner: Any, by_key: dict[str, tuple[str, ...]], allowed: set[str], arm: str = "dense") -> None:
        self.inner, self.by_key, self.allowed, self.arm = inner, by_key, allowed, arm
        self.embedder = getattr(inner, "embedder", None)

    def build(self, chunks) -> None:
        return None

    def __len__(self) -> int:
        return len(self.allowed)

    def search(self, query: str, k: int) -> list[Hit]:
        if not self.allowed or len(self.inner) == 0:
            return []
        out: list[tuple[str, float]] = []
        for h in self.inner.search(query, len(self.inner)):
            out.extend((cid, h.score) for cid in self.by_key.get(h.chunk_id, ()) if cid in self.allowed)
            if len(out) >= k:
                break
        return [Hit(cid, score, i, self.arm) for i, (cid, score) in enumerate(out[:k], start=1)]


RetrieverFactory = Callable[[Any, Any], Any]      # (bm25_arm, dense_arm) -> HybridRetriever đã cấu hình


class VersionedIndex:
    """`retriever_factory` (vd. `lambda b, d: make_hybrid_retriever(settings, llm, b, d)`): tìm bằng HybridRetriever
    của pipeline chính với đúng một arm dense (arm bm25 rỗng). Không có: xếp theo điểm dense thuần.
    `vector_dir`: lưu vector bằng Qdrant trên đĩa (khởi động lại không phải embed lại).
    `dense`: `VectorIndex` dùng chung giữa các snapshot (khóa theo nội dung nên chỉ thêm; mỗi `VersionedIndex` chỉ trả
    chunk của chính nó qua `by_key`); có thì `build()` dùng nó thay vì tự mở.
    `snapshot_id`: snapshot kho mà chỉ mục này được dựng từ (cặp snapshot/chỉ mục của chat)."""

    def __init__(self, store: LegalStore, embedder: Any = None, *, retriever_factory: RetrieverFactory | None = None,
                 vector_dir: Path | None = None, dense: VectorIndex | None = None,
                 snapshot_id: str | None = None, today: Callable[[], date] = date.today) -> None:
        if embedder is None and dense is None:
            raise ValueError("Chỉ mục luật cần embedder (không còn BM25)")
        self.store = store
        self.embedder = embedder if embedder is not None else dense.embedder
        self.retriever_factory = retriever_factory
        self.vector_dir = vector_dir
        self.dense = dense
        self.snapshot_id = snapshot_id
        self.today = today
        self._state = _State({}, {}, frozenset(), None, {}, {})

    @property
    def chunks(self) -> dict[str, VersionedChunk]:
        return self._state.chunks

    @property
    def has_dense(self) -> bool:
        return self._state.dense is not None

    def collect(self) -> tuple[dict[str, VersionedChunk], dict[str, str], frozenset[str], list[Chunk]]:
        """Đọc kho: chunk có phiên bản, build_id đã nạp, văn bản bị bỏ, các hàng để index. Không embed, không ghi."""
        chunks: dict[str, VersionedChunk] = {}
        builds: dict[str, str] = {}
        skipped: set[str] = set()
        rows: list[Chunk] = []
        for doc in self.store.documents():
            if doc.is_consolidated:
                continue
            run = self.store.latest_build(doc.document_key)
            if run is None:
                continue
            try:
                provisions = parse_structure(Path(doc.raw_text_path).read_text(encoding="utf-8"), doc.document_key)
            except OSError:
                provisions = []
            if provisions and is_amendment_only(provisions):
                skipped.add(doc.document_key)
                continue
            builds[doc.document_key] = run.build_id
            for vc in export_chunks(self.store, doc.document_key):
                chunks[vc.chunk_id] = vc
                rows.append(Chunk(vc.chunk_id, doc.document_key, doc.title, None, None, vc.section, vc.text))
        return chunks, builds, frozenset(skipped), rows

    def build(self) -> int:
        chunks, builds, skipped, rows = self.collect()
        dense = (self._state.dense if self._state.dense is not None
                 else self.dense if self.dense is not None
                 else VectorIndex.open_qdrant(self.vector_dir, self.embedder) if self.vector_dir is not None
                 else VectorIndex(self.embedder))
        if dense.key_fn is None:
            dense.key_fn = lambda c: content_key(dense.embedder, c.index_text)
        dense.build(rows)                   # chỉ embed khóa nội dung chưa có
        grouped: dict[str, list[str]] = {}
        for r in rows:
            grouped.setdefault(dense.key_fn(r), []).append(r.chunk_id)
        self._state = _State(chunks, builds, skipped, dense, {r.chunk_id: r for r in rows},
                             {key: tuple(ids) for key, ids in grouped.items()})
        return len(rows)

    def stale(self) -> bool:
        st = self._state
        for doc in self.store.documents():
            if doc.is_consolidated or doc.document_key in st.skipped:
                continue
            run = self.store.latest_build(doc.document_key)
            if run is not None and st.builds.get(doc.document_key) != run.build_id:
                return True
        return False

    def _allowed(self, chunks: dict[str, VersionedChunk], start: date, end: date) -> set[str]:
        """Chunk không rõ ngày bắt đầu chỉ khớp khi hỏi hiện tại (end >= hôm nay), không bao giờ khớp ngày quá khứ."""
        today = self.today()
        return {cid for cid, c in chunks.items()
                if c.valid_on(start, end, today)}

    @property
    def rows(self) -> dict[str, Chunk]:
        """chunk_id -> Chunk (nguồn/đoạn hiển thị) của trạng thái chỉ mục hiện tại."""
        return self._state.rows

    def search(self, query: str, start: date, end: date, k: int) -> list[tuple[VersionedChunk, float]]:
        return self.search_traced(query, start, end, k)[0]

    def search_dense(self, query: str, start: date, end: date, k: int) -> list[tuple[VersionedChunk, float]]:
        """Chỉ arm dense, lọc hiệu lực: không HyDE / rewrite / rerank nên không gọi LLM — tất định, dùng cho cổng truy xuất."""
        st = self._state
        if not st.chunks or k < 1:
            return []
        dense = KeyExpandingArm(st.dense, st.by_key, self._allowed(st.chunks, start, end))
        return [(st.chunks[h.chunk_id], h.score) for h in dense.search(query, k)]

    def search_traced(self, query: str, start: date, end: date, k: int):
        """Như `search`, kèm `RetrievalResult` của HybridRetriever (từng arm, kết quả cuối) để minh bạch; None
        nếu không đi qua HybridRetriever (RRF đơn giản) hoặc không có gì để tìm."""
        st = self._state
        if not st.chunks or k < 1:
            return [], None
        allowed = self._allowed(st.chunks, start, end)
        dense = KeyExpandingArm(st.dense, st.by_key, allowed)
        if self.retriever_factory is not None:
            return self._hybrid_search(st, query, allowed, dense, k)
        return [(st.chunks[h.chunk_id], h.score) for h in dense.search(query, k)], None

    def _hybrid_search(self, st: _State, query: str, allowed: set[str], dense: KeyExpandingArm, k: int):
        """HybridRetriever của pipeline chính (chỉ arm dense); trả `k` Điều (mỗi Điều kèm mọi chunk đã gộp, kể cả
        phiên bản khác của cùng Điều khi mốc là một khoảng), theo thứ tự rerank; kèm `RetrievalResult` gốc."""
        if not allowed:
            return [], None
        retriever = self.retriever_factory(_EmptyArm(), dense)
        retriever._chunks = st.rows
        result = retriever.retrieve(query, k, arms=("dense",))
        out: list[tuple[VersionedChunk, float]] = []
        seen: set[str] = set()
        for h in result.hits:
            for cid in (h.chunk_id, *h.merged):
                if cid in allowed and cid not in seen:
                    seen.add(cid)
                    out.append((st.chunks[cid], h.score))
        return out, result

    def versions_of(self, article_id: str, start: date, end: date) -> list[VersionedChunk]:
        chunks = self._state.chunks
        allowed = self._allowed(chunks, start, end)
        return sorted((c for cid, c in chunks.items() if c.article_id == article_id and cid in allowed),
                      key=lambda c: (c.valid_from, c.chunk_id))


class _EmptyArm:
    def __len__(self) -> int:
        return 0

    def search(self, query: str, k: int) -> list[Hit]:
        return []


__all__ = ["KeyExpandingArm", "ValidityFilteredArm", "VersionedIndex"]
