"""Embed chunk và ghi vào vector store."""

from __future__ import annotations

import logging

from src.core.errors import RetrievalError
from src.domain.documents import Chunk
from src.domain.ports import Embedder
from src.indexing.vector_store import PgVectorStore

logger = logging.getLogger(__name__)


class VectorIndexer:
    """Implement `Indexer` cho phía dense, upsert theo chunk_id.

    Chunk đã có embedding cùng model: text giống thì không gọi API, text khác thì embed lại.
    Metadata (vd. page_start) đọc thẳng từ bảng `chunks` nên không cần cập nhật ở đây.
    """

    def __init__(self, embedder: Embedder, store: PgVectorStore) -> None:
        self._embedder = embedder
        self._store = store

    def index(self, chunks: list[Chunk]) -> None:
        model = self._embedder.model_name
        stored = self._store.get_chunks(model)
        todo = [
            c
            for c in sorted({c.chunk_id: c for c in chunks}.values(), key=lambda c: c.chunk_id)
            if c.chunk_id not in stored or stored[c.chunk_id].text != c.text
        ]
        if not todo:
            logger.info("vector index: %d chunk đã có embedding, không gọi API", len(chunks))
            return

        vectors = self._embedder.embed_documents([c.text for c in todo])
        # Số chiều do Embedder tự kiểm tra; ở đây chỉ chặn lệch số lượng trước khi ghi
        if len(vectors) != len(todo):
            raise RetrievalError(f"embedder trả {len(vectors)} vector cho {len(todo)} chunk")
        self._store.add(model, list(zip(todo, vectors, strict=True)))
        logger.info("vector index: embed %d chunk, bỏ qua %d", len(todo), len(chunks) - len(todo))

    def delete_doc(self, doc_id: str) -> None:
        self._store.delete_doc(doc_id)
