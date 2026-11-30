"""Transactional PostgreSQL document/chunk-set storage (contract v2)."""

from collections.abc import Sequence

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.domain.documents import Chunk, DocType, Document, DocumentWriteResult
from src.domain.errors import DocumentConflictError, MetadataConflictError
from src.domain.figures import Figure, FigureDescription, Icon
from src.storage.models import chunks as chunks_table
from src.storage.models import document_processing, documents
from src.storage.models import figures as figures_table
from src.storage.models import icons as icons_table

CHUNK_METADATA = ("doc_type", "model", "model_year", "language")
MUTABLE_METADATA = tuple(
    field
    for field in Document.model_fields
    if field not in {"doc_id", "checksum_sha256", "format", "retrieved_at"}
)


class PostgresDocumentStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def add(self, document: Document, chunks: list[Chunk]) -> bool:
        return self.write(document, chunks).status in ("stored", "rechunked")

    def write(
        self,
        document: Document,
        chunks: list[Chunk],
        *,
        figures: Sequence[Figure] = (),
        icons: Sequence[Icon] = (),
        update_metadata: bool = False,
        processing_revision: str | None = None,
    ) -> DocumentWriteResult:
        self._validate_chunks(document, chunks)
        try:
            with self.sessions.begin() as session:
                # Serialize before INSERT: concurrent inserts may otherwise conflict on
                # the non-arbiter doc_id PK even with ON CONFLICT(checksum) DO NOTHING.
                lock_key = int.from_bytes(bytes.fromhex(document.checksum_sha256)[:8], signed=True)
                session.execute(select(func.pg_advisory_xact_lock(lock_key)))
                created = (
                    session.execute(
                        insert(documents)
                        .values(**document.model_dump())
                        .on_conflict_do_nothing(index_elements=[documents.c.checksum_sha256])
                        .returning(documents.c.doc_id)
                    ).scalar_one_or_none()
                    is not None
                )
                # Serializes all writes/configs for the same source, including metadata edits.
                row = (
                    session.execute(
                        select(documents)
                        .where(documents.c.checksum_sha256 == document.checksum_sha256)
                        .with_for_update()
                    )
                    .mappings()
                    .one()
                )
                stored = Document.model_validate(dict(row))
                identity_changes = {
                    field: {"stored": getattr(stored, field), "incoming": getattr(document, field)}
                    for field in ("doc_id", "format")
                    if getattr(stored, field) != getattr(document, field)
                }
                if identity_changes:
                    raise MetadataConflictError(stored.doc_id, identity_changes, identity=True)
                changes = {
                    field: {"stored": getattr(stored, field), "incoming": getattr(document, field)}
                    for field in MUTABLE_METADATA
                    if getattr(stored, field) != getattr(document, field)
                }
                if changes and not update_metadata:
                    raise MetadataConflictError(stored.doc_id, changes)
                if changes:
                    values = {field: getattr(document, field) for field in changes}
                    session.execute(
                        update(documents)
                        .where(documents.c.doc_id == stored.doc_id)
                        .values(**values)
                    )
                    session.execute(
                        update(chunks_table)
                        .where(chunks_table.c.doc_id == stored.doc_id)
                        .values(**{field: getattr(document, field) for field in CHUNK_METADATA})
                    )
                    stored = stored.model_copy(update=values)
                existing_chunks = self._read_chunks(
                    session, stored.doc_id, chunks[0].chunk_config_hash
                )
                if processing_revision is not None:
                    previous_revision = session.execute(
                        select(document_processing.c.revision).where(
                            document_processing.c.doc_id == stored.doc_id,
                            document_processing.c.chunk_config_hash == chunks[0].chunk_config_hash,
                        )
                    ).scalar_one_or_none()
                else:
                    previous_revision = None
                if existing_chunks and existing_chunks != chunks:
                    if processing_revision is None or previous_revision == processing_revision:
                        raise DocumentConflictError(
                            "Chunk output changed for an existing config/revision; "
                            "bump processing version"
                        )
                    # The source lock above serializes replacement. Cascading deletes
                    # invalidate only embeddings of this document/config, atomically.
                    session.execute(
                        delete(chunks_table).where(
                            chunks_table.c.doc_id == stored.doc_id,
                            chunks_table.c.chunk_config_hash == chunks[0].chunk_config_hash,
                        )
                    )
                    existing_chunks = []
                if not existing_chunks:
                    session.execute(insert(chunks_table), [chunk.model_dump() for chunk in chunks])
                if processing_revision is not None:
                    statement = insert(document_processing).values(
                        doc_id=stored.doc_id,
                        chunk_config_hash=chunks[0].chunk_config_hash,
                        revision=processing_revision,
                    )
                    session.execute(
                        statement.on_conflict_do_update(
                            index_elements=[
                                document_processing.c.doc_id,
                                document_processing.c.chunk_config_hash,
                            ],
                            set_={"revision": statement.excluded.revision},
                        )
                    )
                if figures:
                    self._upsert_figures(session, figures)
                if icons:
                    self._replace_icons(session, stored.doc_id, icons)
                if created:
                    status = "stored"
                elif not existing_chunks:
                    status = "rechunked"
                elif changes:
                    status = "metadata_updated"
                else:
                    status = "duplicate"
                return DocumentWriteResult(
                    document=stored,
                    chunks=existing_chunks or chunks,
                    status=status,
                    metadata_updated=bool(changes),
                )
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "documents_pkey":
                raise DocumentConflictError(
                    f"doc_id {document.doc_id!r} already has different content; "
                    "use a new version ID"
                ) from exc
            raise

    @staticmethod
    def _upsert_figures(session: Session, figures: Sequence[Figure]) -> None:
        """Ghi đè phần xử lý lại được, giữ `status` đã duyệt."""
        statement = insert(figures_table).values([f.model_dump(mode="json") for f in figures])
        updated = {
            column.name: statement.excluded[column.name]
            for column in figures_table.columns
            if column.name not in ("figure_id", "status")
        }
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[figures_table.c.figure_id], set_=updated
            )
        )

    @staticmethod
    def _replace_icons(session: Session, doc_id: str, icons: Sequence[Icon]) -> None:
        """Từ điển icon sinh lại trọn vẹn mỗi lần ingest, không có trạng thái cần giữ."""
        session.execute(delete(icons_table).where(icons_table.c.doc_id == doc_id))
        session.execute(insert(icons_table), [icon.model_dump(mode="json") for icon in icons])

    def find_figure_description(
        self, image_sha256: str, prompt_version: str, vlm_model: str
    ) -> FigureDescription | None:
        with self.sessions() as session:
            description = session.execute(
                select(figures_table.c.description)
                .where(
                    figures_table.c.image_sha256 == image_sha256,
                    figures_table.c.prompt_version == prompt_version,
                    figures_table.c.vlm_model == vlm_model,
                )
                .limit(1)
            ).scalar_one_or_none()
        return None if description is None else FigureDescription.model_validate(description)

    def list_figures(self, doc_ids: Sequence[str]) -> list[Figure]:
        """Hình của các tài liệu, theo trang và thứ tự; dùng để trích dẫn hình theo số chú thích."""
        with self.sessions() as session:
            rows = session.execute(
                select(figures_table)
                .where(figures_table.c.doc_id.in_(list(doc_ids)))
                .order_by(figures_table.c.doc_id, figures_table.c.figure_id)
            ).mappings()
            return [Figure.model_validate(dict(row)) for row in rows]

    @staticmethod
    def _validate_chunks(document: Document, chunks: list[Chunk]) -> None:
        if not chunks:
            raise ValueError("Cannot store a document without chunks")
        if len({chunk.chunk_config_hash for chunk in chunks}) != 1:
            raise ValueError("Write one complete chunk config at a time")
        for chunk in chunks:
            if chunk.doc_id != document.doc_id:
                raise ValueError("Chunk doc_id does not match document")
            if "\x00" in chunk.text or any("\x00" in name for name in chunk.section_path):
                raise ValueError("Chunk contains uncleaned NUL")
            for field in CHUNK_METADATA:
                if getattr(chunk, field) != getattr(document, field):
                    raise ValueError(f"Chunk {field} does not match document")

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

    @staticmethod
    def _read_chunks(
        session: Session, doc_id: str | None = None, chunk_config_hash: str | None = None
    ) -> list[Chunk]:
        statement = select(chunks_table)
        if doc_id is not None:
            statement = statement.where(chunks_table.c.doc_id == doc_id)
        if chunk_config_hash is not None:
            statement = statement.where(chunks_table.c.chunk_config_hash == chunk_config_hash)
        statement = statement.order_by(
            chunks_table.c.doc_id, chunks_table.c.chunk_config_hash, chunks_table.c.seq
        )
        return [Chunk.model_validate(dict(row)) for row in session.execute(statement).mappings()]

    def list_chunks(
        self, doc_id: str | None = None, *, chunk_config_hash: str | None = None
    ) -> list[Chunk]:
        with self.sessions() as session:
            return self._read_chunks(session, doc_id, chunk_config_hash)

    def delete_doc(self, doc_id: str) -> None:
        with self.sessions.begin() as session:
            session.execute(delete(documents).where(documents.c.doc_id == doc_id))

    def read_snapshot(self, *, chunk_config_hash: str) -> tuple[list[Document], list[Chunk]]:
        """Read the RAG corpus and only the requested config in one DB snapshot.

        `fee_regulation` documents are tool-only sources registered without chunks
        (`ToolDataStore.register_tool_source`), so they are not part of the RAG corpus.
        """
        with self.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            rows = session.execute(
                select(documents)
                .where(documents.c.doc_type != DocType.FEE_REGULATION.value)
                .order_by(documents.c.doc_id)
            ).mappings()
            source_documents = [Document.model_validate(dict(row)) for row in rows]
            return source_documents, self._read_chunks(session, chunk_config_hash=chunk_config_hash)
