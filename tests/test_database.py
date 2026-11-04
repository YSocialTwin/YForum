"""F1: database engine, WAL mode, schema registry."""

import pytest
from sqlalchemy import inspect

from YForum.utils.init_db import create_database_engine, database_exists, initialize_database
from YForum.YServer.classes.schema_migrations import (
    MIGRATIONS,
    SCHEMA_VERSION,
    apply_migrations,
    current_version,
)

pytestmark = pytest.mark.unit

DB = {"type": "sqlite", "sqlite": {"filename": "t.db"}}


def test_sqlite_database_uses_the_write_ahead_log(tmp_path):
    engine = create_database_engine(DB, tmp_path)
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar().lower() == "wal"
    engine.dispose()


def test_initialize_creates_the_rounds_table_and_is_detected(tmp_path):
    assert database_exists(DB, tmp_path) is False
    assert initialize_database(DB, tmp_path) is True
    assert database_exists(DB, tmp_path) is True
    engine = create_database_engine(DB, tmp_path)
    assert "rounds" in inspect(engine).get_table_names()
    engine.dispose()


def test_unsupported_backend_is_refused(tmp_path):
    with pytest.raises(ValueError):
        create_database_engine({"type": "mysql"}, tmp_path)


def test_migrations_are_registered_once(tmp_path):
    engine = create_database_engine(DB, tmp_path)
    assert current_version(engine) == 0
    assert apply_migrations(engine) == SCHEMA_VERSION == max(MIGRATIONS)
    assert apply_migrations(engine) == SCHEMA_VERSION  # idempotent
    with engine.connect() as c:
        rows = c.exec_driver_sql("SELECT version FROM schema_migrations").fetchall()
    assert [r[0] for r in rows] == sorted(MIGRATIONS)
    engine.dispose()
