"""F2: experiment reset, real database switch and migrations run at start-up, reset and change.

Ported in spirit from ``YServerReddit/y_server/routes/experiment_management.py`` (``/reset``, ``/change_db``) with the
deviations of Q-13: reset clears every table, change really switches.
"""

import sqlite3

import pytest
from sqlalchemy import inspect, text

from tests.dbhelpers import fill_every_table, strip_additive_columns
from YForum import ids
from YForum.utils.init_db import create_database_engine
from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import MIGRATIONS, apply_migrations
from YForum.YServer.classes.sequences import forget
from YForum.YServer.database_service import (
    DatabaseChangeError,
    DatabaseManager,
    experiment_tables,
    reset_experiment,
)
from YForum.YServer.federation.tables import ensure_tables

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


def test_start_up_reset_and_database_change_all_run_the_migrations(tmp_path):
    manager = DatabaseManager(DB, tmp_path)
    strip_additive_columns(manager.engine)
    manager.reset()  # reset
    assert "moderated" in {c["name"] for c in inspect(manager.engine).get_columns("post")}
    # database change: an older database is brought up to date when it is opened
    older = create_database_engine(DB_B, tmp_path)
    apply_migrations(older)
    strip_additive_columns(older)
    older.dispose()
    manager.change(DB_B)
    assert "action" in {c["name"] for c in inspect(manager.engine).get_columns("stress_reward")}
    manager.close()
    # start-up on an older file
    older = create_database_engine(DB_B, tmp_path)
    strip_additive_columns(older)
    older.dispose()
    again = DatabaseManager(DB_B, tmp_path)
    assert "stubborn" in {c["name"] for c in inspect(again.engine).get_columns("agent_opinion")}
    again.close()


# ------------------------------------------------------------------------------------- reset


def test_reset_clears_every_table_of_the_experiment_and_keeps_the_emotions(engine):
    apply_migrations(engine)
    ensure_tables(engine)
    written = fill_every_table(engine, federation=True)
    assert len(written) == 33 - 1 + 11  # every model but the emotions, and the federation tables
    deleted = reset_experiment(engine)
    assert set(deleted) == set(written)
    assert all(count == 1 for count in deleted.values())
    with engine.connect() as c:
        for table in written:
            assert c.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar() == 0, table
        assert c.execute(text("SELECT COUNT(*) FROM emotions")).scalar() == 28
        assert c.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar() == len(MIGRATIONS)
    # the reference's /reset leaves these behind (reference-anomalies.md); YForum clears them
    for table in (
        "post_sentiment",
        "post_toxicity",
        "reported",
        "sys_messages",
        "agent_custom_features",
        "memory_items",
    ):
        assert table in deleted


def test_reset_restarts_the_counters_and_the_identifier_stream(engine):
    apply_migrations(engine)
    fill_every_table(engine)
    ids.configure(5, 0)
    first = [ids.new_id() for _ in range(3)]
    ids.configure(5, 4)  # as a run that went on
    reset_experiment(engine, seed=5)
    assert [ids.new_id() for _ in range(3)] == first
    from sqlalchemy.orm import Session

    with Session(engine) as s:
        s.add(m.Interests(interest="x"))
        s.commit()
        assert s.query(m.Interests.seq).scalar() == 1


def test_reset_brings_an_older_schema_up_to_date_and_works_on_an_empty_database(engine):
    deleted = reset_experiment(engine)  # nothing there yet: the schema is created, nothing deleted
    assert set(deleted) <= set(m.MODEL_TABLES)
    assert sum(deleted.values()) == 0
    assert "post" in inspect(engine).get_table_names()


def test_experiment_tables_are_listed_children_first(engine):
    apply_migrations(engine)
    names = experiment_tables(engine)
    assert "emotions" not in names and "schema_migrations" not in names
    assert names.index("post_sentiment") < names.index("post") < names.index("user_mgmt")
    assert names.index("user_mgmt") < len(names)


# ------------------------------------------------------------------------------------- change


def test_change_database_really_switches(tmp_path):
    manager = DatabaseManager(DB, tmp_path)
    adapter = manager.adapter
    manager.adapter.get_or_create_round(1, 1)
    manager.adapter.get_or_create_round(1, 2)
    info = manager.change(DB_B)
    assert info["rounds"] == 0 and info["url"].endswith("b.db") and manager.adapter is adapter
    assert adapter.get_latest_round() is None  # the adapter now reads the other file
    adapter.get_or_create_round(5, 5)
    manager.change(DB)
    assert adapter.get_latest_round()["hour"] == 2  # back on the first one, untouched
    assert sqlite3.connect(tmp_path / "b.db").execute("SELECT COUNT(*) FROM rounds").fetchone() == (
        1,
    )
    manager.close()


def test_a_failed_change_keeps_the_current_database(tmp_path):
    manager = DatabaseManager(DB, tmp_path)
    manager.adapter.get_or_create_round(1, 1)
    bad = {"type": "sqlite", "sqlite": {"filename": "no/such/dir/x.db"}}
    with pytest.raises(DatabaseChangeError):
        manager.change(bad)
    with pytest.raises(DatabaseChangeError):
        manager.change({"type": "mysql"})
    assert manager.url.endswith("a.db") and manager.adapter.get_latest_round()["hour"] == 1
    manager.close()


def test_change_continues_the_identifiers_after_the_rounds_already_stored(tmp_path):
    first = DatabaseManager(DB_B, tmp_path, seed=3)
    first.adapter.get_or_create_round(1, 1)
    first.adapter.get_or_create_round(1, 2)
    first.close()
    manager = DatabaseManager(DB, tmp_path, seed=3)
    manager.change(DB_B)
    ids.configure(3, 2)
    expected = ids.new_id()
    ids.configure(3, 0)
    manager.configure_ids()
    assert ids.new_id() == expected
    manager.close()


def test_a_restart_after_a_client_that_wrote_but_closed_no_round_gets_a_new_epoch(tmp_path):
    from YForum.YServer.classes import models as m
    from YForum.YServer.database_service import stored_epoch

    manager = DatabaseManager(DB, tmp_path, seed=3)
    manager.configure_ids()
    first = [ids.new_id() for _ in range(3)]  # ids of the run that wrote the interests
    from sqlalchemy.orm import Session

    with Session(manager.engine) as session, session.begin():
        for name, iid in zip("abc", first):
            session.add(m.Interests(iid=iid, interest=name))
    assert stored_epoch(manager.engine) == 3  # no round, three rows
    manager.configure_ids()  # the server starts again on the same database
    assert not set(first) & {ids.new_id() for _ in range(3)}
    manager.close()
