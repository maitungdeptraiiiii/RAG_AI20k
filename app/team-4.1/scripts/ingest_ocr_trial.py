"""Create/migrate a private OCR schema, import pinned OCR and optionally serve staging."""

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

from src.api.ocr_trial import create_trial_app
from src.ingestion.ocr.trial_store import import_bundle, load_bundle
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--database-url-env", default="TEST_DATABASE_URL")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument(
        "--chat", action="store_true", help="Enable real agent chat for the trial UI (BM25)"
    )
    parser.add_argument("--port", type=int, default=8089)
    args = parser.parse_args()
    if args.chat and not args.serve:
        parser.error("--chat requires --serve")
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
        if args.serve:
            import uvicorn

            app = create_trial_app(store)
            if args.chat:
                from src.api.ocr_trial_chat import enable_trial_chat

                paths = {
                    name: (app_dir / getattr(settings, name)).resolve()
                    for name in ("data_dir", "config_path")
                }
                enable_trial_chat(app, store, settings.model_copy(update=paths))
            uvicorn.run(app, host="127.0.0.1", port=args.port)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
