"""Transactional PostgreSQL implementation of domain.ports.DocumentStore."""

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.domain.documents import Chunk, Document
from src.storage.models import chunks as chunks_table
from src.storage.models import documents


class PostgresDocumentStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def add(self, document: Document, chunks: list[Chunk]) -> bool:
        if not chunks:
            raise ValueError("Cannot store a document without chunks")
        for chunk in chunks:
            if chunk.doc_id != document.doc_id:
                raise ValueError("Chunk doc_id does not match document")
            for field in ("doc_type", "model", "model_year", "language"):
                if getattr(chunk, field) != getattr(document, field):
                    raise ValueError(f"Chunk {field} does not match document")
        try:
            with self.sessions.begin() as session:
                statement = (
                    insert(documents)
                    .values(**document.model_dump())
                    .on_conflict_do_nothing(index_elements=[documents.c.checksum_sha256])
                    .returning(documents.c.doc_id)
                )
                if session.execute(statement).scalar_one_or_none() is None:
                    return False
                session.execute(insert(chunks_table), [chunk.model_dump() for chunk in chunks])
        except IntegrityError as exc:
            # Only a document ID collision is a version conflict. Preserve other DB errors.
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "documents_pkey":
                raise ValueError(
                    f"doc_id {document.doc_id!r} already has different content; "
                    "use a new version ID"
                ) from exc
            raise
        return True

    def get_document(self, doc_id: str) -> Document | None:
        with self.sessions() as session:
            row = (
                session.execute(select(documents).where(documents.c.doc_id == doc_id))
                .mappings()
                .one_or_none()
            )
            return Document.model_validate(dict(row)) if row is not None else None

    def list_documents(self) -> list[Document]:
        with self.sessions() as session:
            rows = session.execute(select(documents).order_by(documents.c.doc_id)).mappings()
            return [Document.model_validate(dict(row)) for row in rows]

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        with self.sessions() as session:
            row = (
                session.execute(select(chunks_table).where(chunks_table.c.chunk_id == chunk_id))
                .mappings()
                .one_or_none()
            )
            return Chunk.model_validate(dict(row)) if row is not None else None

    def list_chunks(self, doc_id: str | None = None) -> list[Chunk]:
        statement = select(chunks_table)
        if doc_id is not None:
            statement = statement.where(chunks_table.c.doc_id == doc_id)
        statement = statement.order_by(
            chunks_table.c.doc_id, chunks_table.c.chunk_config_hash, chunks_table.c.seq
        )
        with self.sessions() as session:
            return [
                Chunk.model_validate(dict(row)) for row in session.execute(statement).mappings()
            ]

    def delete_doc(self, doc_id: str) -> None:
        with self.sessions.begin() as session:
            session.execute(delete(documents).where(documents.c.doc_id == doc_id))

    def read_snapshot(self) -> tuple[list[Document], list[Chunk]]:
        """Read both tables in one repeatable-read transaction for the CLI exporter."""
        with self.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            document_rows = session.execute(
                select(documents).order_by(documents.c.doc_id)
            ).mappings()
            source_documents = [Document.model_validate(dict(row)) for row in document_rows]
            chunk_rows = session.execute(
                select(chunks_table).order_by(
                    chunks_table.c.doc_id, chunks_table.c.chunk_config_hash, chunks_table.c.seq
                )
            ).mappings()
            return source_documents, [Chunk.model_validate(dict(row)) for row in chunk_rows]
