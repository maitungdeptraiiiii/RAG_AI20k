from pathlib import Path

import pytest

from src.core.config import Settings

ENV_VARS = (
    "DATABASE_URL",
    "EMBEDDING_MODEL",
    "EMBEDDING_BASE_URL",
    "OPENROUTER_API_KEY",
    "DATA_DIR",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults_match_env_example():
    s = Settings(_env_file=None)
    assert s.embedding_model == "openai/text-embedding-3-small"
    assert s.embedding_base_url == "https://openrouter.ai/api/v1"
    assert s.openrouter_api_key is None
    assert s.database_url is None


def test_env_example_has_every_embedding_var():
    example = (Path(__file__).parents[2] / ".env.example").read_text(encoding="utf-8")
    for name in ("EMBEDDING_MODEL", "EMBEDDING_BASE_URL", "OPENROUTER_API_KEY"):
        assert f"\n{name}=" in example


def test_reads_env_file(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OPENROUTER_API_KEY=sk-or-test\nEMBEDDING_MODEL=other/model\n", encoding="utf-8")
    s = Settings(_env_file=env)
    assert s.openrouter_api_key.get_secret_value() == "sk-or-test"
    assert s.embedding_model == "other/model"


def test_environment_overrides_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("EMBEDDING_MODEL=from/file\n", encoding="utf-8")
    monkeypatch.setenv("EMBEDDING_MODEL", "from/env")
    assert Settings(_env_file=env).embedding_model == "from/env"


def test_api_key_hidden_in_repr(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret")
    assert "sk-or-secret" not in repr(Settings(_env_file=None))
