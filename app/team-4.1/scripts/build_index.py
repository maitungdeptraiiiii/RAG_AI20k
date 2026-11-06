"""CLI: embed chunk trong DB vào pgvector (bảng chunk_embeddings). Chạy sau scripts.ingest.

Chỉ embed chunk của chunk config hiện tại (configs/*.yaml mục ingestion) chưa có vector của
EMBEDDING_MODEL; chạy lại không gọi API. BM25 không cần build trước: index nằm trong RAM,
dựng lại từ chunk mỗi lần retrieval chạy.

Chạy từ app/team-4.1 (cần DATABASE_URL và OPENROUTER_API_KEY trong .env):
    python -m scripts.build_index
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import yaml
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import get_settings
from src.core.errors import RetrievalError
from src.indexing.vector import VectorIndexer
from src.indexing.vector_store import PgVectorStore
from src.ingestion.wiring import make_chunker
from src.retrieval.embedder import make_embedder
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=settings.config_path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if not settings.database_url:
        print("cần DATABASE_URL trong .env", file=sys.stderr)
        return 1
    try:
        config_hash = make_chunker(
            settings.model_copy(update={"config_path": args.config})
        ).config_hash()
    except (OSError, ValueError, yaml.YAMLError) as e:
        print(f"không đọc được config: {e}", file=sys.stderr)
        return 1

    engine = make_engine(settings.database_url)
    try:
        sessions = make_session_factory(engine)
        chunks = PostgresDocumentStore(sessions).list_chunks(chunk_config_hash=config_hash)
        if not chunks:
            print(f"DB chưa có chunk config {config_hash}; chạy ingest trước", file=sys.stderr)
            return 1
        embedder = make_embedder(settings)
        store = PgVectorStore(sessions, chunk_config_hash=config_hash)
        VectorIndexer(embedder, store).index(chunks)
        indexed = len(store.existing_ids(embedder.model_name))
        print(f"chunk config {config_hash}: {indexed}/{len(chunks)} chunk có vector")
    except RetrievalError as e:
        print(f"{e}", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        # Lỗi driver có thể chứa credentials; chỉ in thông báo ngắn như scripts.ingest
        print("Thao tác DB lỗi; kiểm tra kết nối và đã chạy alembic upgrade head", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
