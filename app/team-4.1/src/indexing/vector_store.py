"""Lưu và tìm vector trong pgvector (bảng `chunk_embeddings`)."""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.core.errors import RetrievalError
from src.domain.documents import Chunk
from src.storage.models import EMBEDDING_DIM, chunk_embeddings
from src.storage.models import chunks as chunks_table


class PgVectorStore:
    """Vector ở bảng `chunk_embeddings`, nội dung chunk join từ bảng `chunks` của Ingestion.

    Chunk phải được ingest trước khi `add`. `chunk_config_hash` giới hạn đọc/tìm trong
    một bộ chunk: vector của config khác vẫn giữ (đổi lại config không phải embed lại) nhưng
    không lẫn vào kết quả. score = 1 - cosine distance; thứ tự `order by distance, chunk_id`
    (câu SQL `<=>` của contract).
    """

    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        chunk_config_hash: str,
        timeout_s: float | None = None,
    ) -> None:
        self._sessions = sessions
        self._chunk_config_hash = chunk_config_hash
        self._timeout_s = timeout_s

    def _set_timeout(self, session):
        if self._timeout_s is not None:
            session.execute(
                select(
                    func.set_config(
                        "statement_timeout", str(max(1, int(self._timeout_s * 1000))), True
                    )
                )
            )

    def _scoped(self, statement, model: str):
        return statement.select_from(chunks_table.join(chunk_embeddings)).where(
            chunk_embeddings.c.embedding_model == model,
            chunks_table.c.chunk_config_hash == self._chunk_config_hash,
        )

    def existing_ids(self, model: str) -> set[str]:
        with self._sessions() as session:
            self._set_timeout(session)
            return set(session.scalars(self._scoped(select(chunks_table.c.chunk_id), model)))

    def get_chunks(self, model: str) -> dict[str, Chunk]:
        with self._sessions() as session:
            rows = session.execute(self._scoped(select(chunks_table), model)).mappings()
            return {row["chunk_id"]: Chunk.model_validate(dict(row)) for row in rows}

    def add(self, model: str, items: list[tuple[Chunk, list[float]]]) -> None:
        """Upsert theo (chunk_id, model). Chunk trùng trong `items` thì lấy vector sau cùng."""
        rows = {
            chunk.chunk_id: {"chunk_id": chunk.chunk_id, "embedding_model": model, "embedding": v}
            for chunk, v in items
        }
        if not rows:
            return
        for row in rows.values():
            if len(row["embedding"]) != EMBEDDING_DIM:
                raise RetrievalError(
                    f"vector {len(row['embedding'])} chiều, cột embedding cần {EMBEDDING_DIM}"
                )
        statement = insert(chunk_embeddings)
        statement = statement.on_conflict_do_update(
            index_elements=[chunk_embeddings.c.chunk_id, chunk_embeddings.c.embedding_model],
            set_={"embedding": statement.excluded.embedding},
        )
        try:
            with self._sessions.begin() as session:
                session.execute(statement, list(rows.values()))
        except IntegrityError as e:
            raise RetrievalError("có chunk chưa nằm trong bảng chunks; chạy ingest trước") from e

    def delete_doc(self, doc_id: str) -> None:
        """Xóa vector của doc ở mọi model và mọi chunk config."""
        of_doc = select(chunks_table.c.chunk_id).where(chunks_table.c.doc_id == doc_id)
        with self._sessions.begin() as session:
            session.execute(delete(chunk_embeddings).where(chunk_embeddings.c.chunk_id.in_(of_doc)))

    def search(
        self, model: str, query: list[float], top_k: int, doc_ids: set[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        if top_k <= 0 or doc_ids == set():
            return []
        distance = chunk_embeddings.c.embedding.cosine_distance(query)
        statement = self._scoped(select(chunks_table, (1 - distance).label("score")), model)
        if doc_ids is not None:
            statement = statement.where(chunks_table.c.doc_id.in_(doc_ids))
        statement = statement.order_by(distance, chunks_table.c.chunk_id).limit(top_k)
        with self._sessions() as session:
            self._set_timeout(session)
            rows = session.execute(statement).mappings().all()
        columns = [c.name for c in chunks_table.columns]
        return [
            (Chunk.model_validate({k: row[k] for k in columns}), float(row["score"]))
            for row in rows
        ]
