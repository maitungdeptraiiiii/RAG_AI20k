"""PostgreSQL tests opt in through TEST_DATABASE_URL and use a disposable unique schema."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore


@pytest.fixture
def postgres_store(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    schema = f"ingestion_test_{uuid.uuid4().hex}"
    admin = make_engine(database_url)
    engine = None
    try:
        with admin.begin() as connection:
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            connection.execute(CreateSchema(schema))
        url = make_url(database_url).update_query_dict(
            {"options": f"-csearch_path={schema},public"}
        )
        test_url = url.render_as_string(hide_password=False)
        monkeypatch.setenv("DATABASE_URL", test_url)
        app_dir = Path(__file__).resolve().parents[2]
        config = Config(str(app_dir / "alembic.ini"))
        command.upgrade(config, "ingestion_v2_sections")
        engine = make_engine(test_url)
        yield PostgresDocumentStore(make_session_factory(engine)), engine, config
    finally:
        if engine is not None:
            engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        admin.dispose()
