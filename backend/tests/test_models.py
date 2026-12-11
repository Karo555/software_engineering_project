"""Checks on the PostgreSQL models and migrations that need no database."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.config import get_settings
from app.db.models import Base

TABLES = Base.metadata.tables
BACKEND_DIR = Path(__file__).resolve().parents[1]


def ddl(element) -> str:
    return str(element.compile(dialect=postgresql.dialect()))


def test_has_the_expected_tables():
    assert set(TABLES) == {"users", "refresh_tokens", "chat_sessions", "chat_messages"}


def test_foreign_keys_cascade_on_delete():
    expected = {
        ("refresh_tokens", "user_id"): "users.id",
        ("chat_sessions", "user_id"): "users.id",
        ("chat_messages", "session_id"): "chat_sessions.id",
    }
    for (table, column), target in expected.items():
        (foreign_key,) = TABLES[table].c[column].foreign_keys
        assert foreign_key.target_fullname == target
        assert foreign_key.ondelete == "CASCADE"


def test_email_is_unique_ignoring_case():
    (index,) = (i for i in TABLES["users"].indexes if i.name == "uq_users_email_lower")
    assert index.unique
    assert "lower(email)" in ddl(CreateIndex(index))


def test_role_is_user_or_assistant():
    assert "CHECK (role IN ('user', 'assistant'))" in ddl(CreateTable(TABLES["chat_messages"]))


def test_only_optional_columns_are_nullable():
    nullable = {
        (table.name, column.name)
        for table in TABLES.values()
        for column in table.columns
        if column.nullable
    }
    assert nullable == {("users", "display_name"), ("chat_sessions", "title")}


def test_migrations_have_a_single_head():
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    assert ScriptDirectory.from_config(config).get_heads() == ["0002"]


def test_migration_uses_the_same_constraint_names_as_the_models(monkeypatch, capsys, settings):
    # Offline mode prints the SQL instead of connecting, so no database is needed.
    monkeypatch.setenv("POSTGRES_USER", settings.postgres_user)
    monkeypatch.setenv("POSTGRES_PASSWORD", "postgres-password")
    monkeypatch.setenv("POSTGRES_DB", settings.postgres_db)
    monkeypatch.setenv("NEO4J_PASSWORD", "neo4j-password")
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    get_settings.cache_clear()

    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head", sql=True)
    get_settings.cache_clear()

    sql = capsys.readouterr().out
    names = {c.name for table in TABLES.values() for c in table.constraints}
    names |= {i.name for table in TABLES.values() for i in table.indexes}
    for name in names:
        assert f" {name} " in sql
