"""Dựng chỉ mục kho luật có phiên bản với đúng bộ tìm kiếm của pipeline chính (dùng chung cho server và eval).

    Dense khóa theo nội dung (embedder + cache embedding như pipeline chính, HyDE theo ADVANCED) -> rerank (RERANK_BACKEND); không còn BM25

Arm dense được lọc theo hiệu lực tại mốc trước khi gộp / rerank (xem `ValidityFilteredArm`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rag.config import Settings
from rag.legal.store import LegalStore
from rag.temporal.index import VersionedIndex


def legal_embedder(settings: Settings):
    from rag.index.embedder import EmbeddingCache, make_embedder

    return make_embedder(settings.embed_model, settings.embed_dim,
                         cache=EmbeddingCache(settings.cache_dir / "embeddings.sqlite"),
                         jina_api_key=settings.jina_api_key)


def legal_vector_dir(settings: Settings) -> Path:
    return settings.data_dir / "legal" / "vector-v2"


def _legal_key_fn(embedder: Any):
    from rag.index.content_key import content_key

    return lambda c: content_key(embedder, c.index_text)


def open_legal_dense(settings: Settings):
    """Mở vector store luật (`vector-v2`, khóa theo nội dung); server và CLI dùng chung."""
    from rag.index.vector_index import VectorIndex

    embedder = legal_embedder(settings)
    return VectorIndex.open_qdrant(legal_vector_dir(settings), embedder, key_fn=_legal_key_fn(embedder))


def make_versioned_index(settings: Settings, llm: Any, store: LegalStore, *, embedder: Any = None,
                         vector_dir: Path | None = None, reranker: Any = None, dense: Any = None,
                         snapshot_id: str | None = None) -> VersionedIndex:
    """Cần `embedder` hoặc `dense` (chỉ dense, qua HybridRetriever + rerank). Reranker dùng chung giữa các lần
    tìm. `dense`: `VectorIndex` dùng chung giữa các snapshot (mở một lần); `snapshot_id`: snapshot kho của chỉ mục."""
    from rag.pipeline import make_hybrid_retriever
    from rag.retrieve.rerank import make_reranker

    if reranker is None:
        reranker = make_reranker(settings.rerank_backend, cache_path=settings.cache_dir / "rerank.sqlite")

    def factory(bm25, dense):
        return make_hybrid_retriever(settings, llm, bm25, dense, reranker=reranker)

    if dense is not None and dense.key_fn is None:
        dense.key_fn = _legal_key_fn(dense.embedder)
    return VersionedIndex(store, embedder, retriever_factory=factory, vector_dir=vector_dir, dense=dense,
                          snapshot_id=snapshot_id)


def cli_prepare_index(settings: Settings, snapshots: Any):
    """`W05Context.prepare_index` cho CLI (`rag.watch`, `rag.legal`): chỉ mục dense của snapshot nháp, vector khóa theo nội
    dung ở ``legal_vector_dir(settings)`` (mở lười ở lần dùng đầu). Không gọi LLM (cổng chỉ cần dense). Không dựng được embedder
    (thiếu khóa...) -> None: cổng truy xuất giữ mục thay đổi luật thay vì cho qua."""
    import logging
    import threading

    try:
        embedder = legal_embedder(settings)
    except Exception as exc:  # noqa: BLE001 — mọi lỗi dựng embedder đều nghĩa là không có chỉ mục
        logging.getLogger(__name__).warning("Không dựng được embedder cho chỉ mục luật: %s", exc)
        return None
    lock = threading.Lock()
    opened: list[Any] = []

    def prepare(snapshot_id: str) -> VersionedIndex:
        from rag.index.vector_index import VectorIndex

        with lock:
            if not opened:
                try:
                    opened.append(VectorIndex.open_qdrant(legal_vector_dir(settings), embedder,
                                                          key_fn=_legal_key_fn(embedder)))
                except Exception as exc:  # noqa: BLE001 — thường là Qdrant cục bộ đang bị tiến trình khác giữ khóa
                    raise RuntimeError("Không mở được kho vector luật (có thể server đang giữ khóa): hãy dừng server "
                                       f"hoặc dùng Qdrant server. Chi tiết: {type(exc).__name__}: {exc}") from exc
        index = VersionedIndex(snapshots.store(snapshot_id), dense=opened[0], snapshot_id=snapshot_id)
        index.build()
        return index

    return prepare


__all__ = ["cli_prepare_index", "legal_embedder", "legal_vector_dir", "make_versioned_index", "open_legal_dense"]
