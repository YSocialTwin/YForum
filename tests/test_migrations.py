"""F2: additive migrations and the upgrade of a database created by F1.

Ported in spirit from the behaviour of ``YServerReddit/y_server/schema_migrations.py`` (``ensure_moderation_schema``,
``ensure_*`` helpers of ``y_server/__init__.py``): idempotent, additive, no data lost.
"""

import sqlite3

import pytest
from sqlalchemy import inspect, text

from tests.dbhelpers import strip_additive_columns
from YForum import ids
from YForum.utils.init_db import create_database_engine
from YForum.utils.schema_snapshot import snapshot
from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import (
    ADDITIVE_COLUMNS,
    MIGRATIONS,
    apply_migrations,
    current_version,
)
from YForum.YServer.classes.sequences import forget

pytestmark = pytest.mark.unit

DB = {"type": "sqlite", "sqlite": {"filename": "a.db"}}
DB_B = {"type": "sqlite", "sqlite": {"filename": "b.db"}}


@pytest.fixture
def engine(tmp_path):
    eng = create_database_engine(DB, tmp_path)
    ids.configure(0, 0)
    yield eng
    forget(eng)
    eng.dispose()


def _f1_database(path):
    """A database as F1 created it: only ``rounds``, without ``seq``."""
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE rounds (id VARCHAR(36) NOT NULL, day INTEGER NOT NULL, hour INTEGER NOT NULL, "
            "PRIMARY KEY (id), CONSTRAINT uq_round_day_hour UNIQUE (day, hour))"
        )
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT)"
        )
        conn.execute("INSERT INTO schema_migrations VALUES (1, 'initial schema: rounds (F1)', 't')")
        # inserted out of order on purpose: seq follows (day, hour), not the insertion order
        conn.executemany(
            "INSERT INTO rounds VALUES (?, ?, ?)",
            [("r-b", 1, 2), ("r-a", 1, 1), ("r-d", 2, 1), ("r-c", 1, 3)],
        )


def test_a_new_database_is_at_the_current_version_and_migrating_again_changes_nothing(engine):
    assert apply_migrations(engine) == max(MIGRATIONS)
    before = snapshot(engine)
    assert apply_migrations(engine) == max(MIGRATIONS)
    assert snapshot(engine) == before
    assert len(before["tables"]) == 34  # the 33 models and the registry


def test_an_f1_database_gets_its_seq_and_the_other_tables(tmp_path):
    path = tmp_path / "a.db"
    _f1_database(path)
    engine = create_database_engine(DB, tmp_path)
    assert current_version(engine) == 1
    assert apply_migrations(engine) == max(MIGRATIONS)
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, day, hour, seq FROM rounds ORDER BY seq")).all()
    # F1 wrote day and hour from 1; the upgrade moves them to the reference origin (Q-12 = B)
    assert rows == [("r-a", 0, 0, 1), ("r-b", 0, 1, 2), ("r-c", 0, 2, 3), ("r-d", 1, 0, 4)]
    snap = snapshot(engine)["tables"]["rounds"]
    assert snap["columns"]["seq"]["nullable"] is False
    assert {tuple(u["columns"]) for u in snap["unique"]} >= {("day", "hour"), ("seq",)}
    assert set(m.MODEL_TABLES) <= set(inspect(engine).get_table_names())
    # the registry kept the version F1 had and added the new ones once
    with engine.connect() as c:
        assert [
            r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY 1"))
        ] == [1, 2, 3]
    assert apply_migrations(engine) == max(MIGRATIONS)
    engine.dispose()


def test_the_additive_columns_and_indexes_come_back_and_keep_the_data(engine):
    apply_migrations(engine)
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO post (id, tweet, round, user_id, seq, moderated, is_moderation_comment) "
                "VALUES ('p1', 'hello', 'r', 'u', 1, 0, 0), ('p2', 'again', 'r', 'u', 2, 0, 0)"
            )
        )
        c.execute(
            text(
                "INSERT INTO stress_reward (id, uid, variable, value, type, tid) VALUES ('s','u','stress',0.5,'aggregate','r')"
            )
        )
    strip_additive_columns(engine)
    assert "moderated" not in {c["name"] for c in inspect(engine).get_columns("post")}
    apply_migrations(engine)
    snap = snapshot(engine)["tables"]
    for table, columns in ADDITIVE_COLUMNS.items():
        for name, _ in columns:
            assert name in snap[table]["columns"], f"{table}.{name}"
    with engine.connect() as c:
        assert c.execute(
            text("SELECT moderated, is_moderation_comment FROM post ORDER BY seq")
        ).all() == [(0, 0), (0, 0)]
        assert c.execute(text("SELECT action FROM stress_reward")).scalar() is None
        assert c.execute(text("SELECT COUNT(*) FROM post")).scalar() == 2
    names = {ix["name"] for ix in inspect(engine).get_indexes("post")}
    assert {"idx_post_comment_action_id_uniq", "idx_post_comment_dedupe_uniq"} <= names
    memory = {ix["name"] for ix in inspect(engine).get_indexes("memory_interaction_events")}
    assert "ix_memory_interaction_events_last_accessed_round" in memory


def _legacy_ysocial_database(path, with_user=False):
    """A database as the YSocial standard platform creates it: ``user_mgmt`` without ``seq``, ``schema_migrations`` there."""
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE user_mgmt (id INTEGER PRIMARY KEY, username TEXT, email TEXT);
        CREATE TABLE post (id INTEGER PRIMARY KEY, tweet TEXT);
        CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT);
        INSERT INTO schema_migrations VALUES (1, 'old', 'x');
        """
    )
    if with_user:
        con.execute("INSERT INTO user_mgmt (username, email) VALUES ('a', 'a@x')")
    con.commit()
    con.close()


def test_an_empty_ysocial_database_is_rebuilt_in_yforums_schema(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_ysocial_database(path)
    engine = create_database_engine({"type": "sqlite", "sqlite": {"filename": str(path)}})
    apply_migrations(engine)
    assert "seq" in {c["name"] for c in inspect(engine).get_columns("user_mgmt")}
    assert current_version(engine) == max(MIGRATIONS)
    apply_migrations(engine)  # idempotent


def test_a_ysocial_database_with_data_is_refused_untouched(tmp_path):
    from YForum.YServer.classes.schema_migrations import ForeignDatabaseError

    path = tmp_path / "legacy.db"
    _legacy_ysocial_database(path, with_user=True)
    engine = create_database_engine({"type": "sqlite", "sqlite": {"filename": str(path)}})
    with pytest.raises(ForeignDatabaseError, match="1 users"):
        apply_migrations(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM user_mgmt")).scalar() == 1
