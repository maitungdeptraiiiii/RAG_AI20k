"""Embed chunk và ghi vào vector store."""

from __future__ import annotations

import logging

from src.core.errors import RetrievalError
from src.domain.documents import Chunk
from src.domain.ports import Embedder
from src.indexing.vector_store import VectorStore

logger = logging.getLogger(__name__)


class VectorIndexer:
    """Implement `Indexer` cho phía dense. Chunk đã có embedding cùng model thì bỏ qua."""

    def __init__(self, embedder: Embedder, store: VectorStore) -> None:
        self._embedder = embedder
        self._store = store

    def index(self, chunks: list[Chunk]) -> None:
        model = self._embedder.model_name
        existing = self._store.existing_ids(model)
        todo = sorted(
            {c.chunk_id: c for c in chunks if c.chunk_id not in existing}.values(),
            key=lambda c: c.chunk_id,
        )
        if not todo:
            logger.info("vector index: %d chunk đã có embedding, không gọi API", len(chunks))
            return

        vectors = self._embedder.embed_documents([c.text for c in todo])
        # Kiểm tra trước khi ghi: một vector sai thì không ghi gì cả
        if len(vectors) != len(todo):
            raise RetrievalError(f"embedder trả {len(vectors)} vector cho {len(todo)} chunk")
        for chunk, vector in zip(todo, vectors, strict=True):
            if len(vector) != self._embedder.dim:
                raise RetrievalError(
                    f"{chunk.chunk_id}: vector {len(vector)} chiều, cần {self._embedder.dim}"
                )
        self._store.add(model, list(zip(todo, vectors, strict=True)))
        logger.info("vector index: embed %d chunk, bỏ qua %d", len(todo), len(chunks) - len(todo))

    def delete_doc(self, doc_id: str) -> None:
        self._store.delete_doc(doc_id)
