"""Import archived OCR evaluation bundles into a dedicated local PostgreSQL schema."""

import argparse
import json
import os
import re
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema

from src.ingestion.ocr.trial_store import import_bundle, load_bundle
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--database-url-env", default="TEST_DATABASE_URL")
    args = parser.parse_args()
    if not re.fullmatch(r"ocr_trial_[a-z0-9_]+", args.schema):
        raise ValueError("Schema must be named ocr_trial_*")
    load_bundle(args.bundle)
    from src.core.config import Settings

    app_dir = Path(__file__).resolve().parents[1]
    settings = Settings(_env_file=app_dir / ".env")
    database_url = os.environ.get(args.database_url_env)
    if database_url is None and args.database_url_env == "DATABASE_URL":
        database_url = settings.database_url
    if not database_url:
        raise ValueError(f"Missing {args.database_url_env}")
    url = make_url(database_url)
    if url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("This trial CLI accepts local PostgreSQL only")
    admin = make_engine(url.render_as_string(hide_password=False))
    with admin.begin() as conn:
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        extension_schema = conn.exec_driver_sql(
            "SELECT n.nspname FROM pg_extension e "
            "JOIN pg_namespace n ON n.oid=e.extnamespace WHERE e.extname='vector'"
        ).scalar_one()
        if extension_schema != "public":
            raise ValueError("Trial database vector extension must be installed in public")
        conn.execute(CreateSchema(args.schema, if_not_exists=True))
    admin.dispose()
    scoped = url.update_query_dict(
        {"options": f"-csearch_path={args.schema},public"}
    ).render_as_string(hide_password=False)
    engine = make_engine(scoped)
    try:
        with engine.connect() as conn:
            if conn.exec_driver_sql("SELECT current_schema()").scalar_one() != args.schema:
                raise ValueError("PostgreSQL did not honor trial schema")
        app_dir = Path(__file__).resolve().parents[1]
        with patch.dict(os.environ, {"DATABASE_URL": scoped}):
            command.upgrade(Config(str(app_dir / "alembic.ini")), "head")
        store = PostgresDocumentStore(make_session_factory(engine))
        print(json.dumps(import_bundle(store, args.bundle), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
