"""F2: reset and database change through the orchestrator core, optional Redis, PostgreSQL code path.

PostgreSQL is only exercised when a server is reachable (``YFORUM_TEST_POSTGRES_URL``, a SQLAlchemy URL of an empty
database) or can be started from ``initdb``/``postgres`` as an unprivileged user; otherwise those tests are skipped
with the reason.
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import types

import pytest
from sqlalchemy import create_engine, inspect, text

from YForum import ids
from YForum.utils.init_db import create_database_engine, database_url
from YForum.YServer.classes.schema_migrations import MIGRATIONS, apply_migrations
from YForum.YServer.classes.sequences import forget
from YForum.YServer.database_service import DatabaseManager, reset_experiment
from YForum.YServer.redis_support import create_redis_client
from YForum.YServer.server import ForumServerCore

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}
OTHER = {"type": "sqlite", "sqlite": {"filename": "other.db"}}


def make(tmp_path, **extra):
    sim = {"seed": 5, "simulation": {"num_slots_per_day": 3}, **extra}
    return ForumServerCore(DB, str(tmp_path), 1, "srv", 60, sim)


def rounds(path):
    with sqlite3.connect(path) as db:
        return db.execute("select day, hour from rounds order by day, hour").fetchall()


@pytest.mark.unit
def test_server_reset_clears_the_experiment_and_restarts_the_clock(tmp_path):
    server = make(tmp_path)
    server.register_client("a", 1)
    server.submit_actions("a", [])
    assert server.slot == 2 and len(rounds(tmp_path / "server.db")) == 2
    with pytest.raises(RuntimeError):  # a client is registered
        server.reset_experiment()
    deleted = server.reset_experiment(force=True)
    assert deleted["rounds"] == 2
    assert (server.day, server.slot) == (1, 1) and rounds(tmp_path / "server.db") == [(1, 1)]
    assert server.get_state()["submitted_clients"] == []
    (tmp_path / "x").mkdir()
    assert make(tmp_path / "x").reset_experiment() is not None  # nobody registered: no force needed


@pytest.mark.unit
def test_server_change_database_resumes_from_the_other_database(tmp_path):
    other = DatabaseManager(OTHER, tmp_path, seed=5)
    for hour in (1, 2, 3):
        other.adapter.get_or_create_round(4, hour)
    other.close()
    server = make(tmp_path)
    info = server.change_database(OTHER)
    assert info["rounds"] == 3 and (server.day, server.slot) == (4, 3)
    assert server.engine is server.database.engine
    assert rounds(tmp_path / "server.db") == [(1, 1)]  # the first database was left alone
    server.change_database(DB)
    assert (server.day, server.slot) == (1, 1)


@pytest.mark.unit
def test_server_with_a_redis_section_that_cannot_connect_still_starts(tmp_path):
    server = make(tmp_path, redis={"enabled": True, "host": "127.0.0.1", "port": 1})
    assert server.db.use_redis is False and server.db.redis_client is None


# ---------------------------------------------------------------------------------------- redis


@pytest.mark.unit
@pytest.mark.parametrize("config", [None, {}, {"enabled": False, "host": "h"}, "x"])
def test_redis_is_off_unless_enabled(config):
    assert create_redis_client(config) is None


@pytest.mark.unit
def test_redis_without_a_host_or_without_the_package_is_not_an_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=None))
    assert create_redis_client({"enabled": True}) is None  # no host
    monkeypatch.setitem(sys.modules, "redis", None)  # import raises ImportError
    assert create_redis_client({"enabled": True, "host": "h"}) is None


@pytest.mark.unit
def test_redis_client_is_built_from_the_configuration(monkeypatch):
    calls = {}

    class FakeRedis:
        def __init__(self, **kwargs):
            calls.update(kwargs)

        def ping(self):
            calls["pinged"] = True

    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=FakeRedis))
    config = {"enabled": True, "host": "cache", "port": 6380, "db": 2, "password": "pw"}
    client = create_redis_client(config)
    assert isinstance(client, FakeRedis) and calls["pinged"]
    assert (calls["host"], calls["port"], calls["db"], calls["password"]) == (
        "cache",
        6380,
        2,
        "pw",
    )


@pytest.mark.unit
def test_adapter_exposes_the_redis_helpers_of_the_sibling_platforms(tmp_path):
    manager = DatabaseManager(DB, tmp_path)
    adapter = manager.adapter
    assert adapter.use_redis is False
    assert (
        adapter._redis_key("post", "7") == "yforum:post:7"
        and adapter._redis_key("post") == "yforum:post"
    )
    assert adapter.get_redis_key_pattern("follow") == "yforum:follow:*"
    assert (
        adapter.consolidate_redis_to_sqlite(1) == {}
        and adapter.cleanup_old_posts_from_redis(1, 1) == {}
    )
    manager.close()


# ---------------------------------------------------------------------------------------- postgres


@pytest.mark.unit
def test_postgresql_url_is_built_with_an_encoded_password(tmp_path):
    cfg = {
        "type": "postgresql",
        "postgresql": {
            "host": "db",
            "port": 5433,
            "database": "forum_x",
            "username": "u",
            "password": "p@ss/w",
        },
    }
    assert database_url(cfg) == "postgresql+psycopg2://u:p%40ss%2Fw@db:5433/forum_x"
    assert database_url({"type": "postgresql", "postgresql": {"password": ""}}).endswith(
        "postgres@localhost:5432/yforum"
    )
    assert database_url(DB, tmp_path) == f"sqlite:///{tmp_path / 'server.db'}"


def _postgres_url(tmp_path_factory):
    url = os.environ.get("YFORUM_TEST_POSTGRES_URL")
    if url:
        return url, None
    try:
        import psycopg2  # noqa: F401
    except ImportError:
        pytest.skip("PostgreSQL not tested: the psycopg2 package is not installed")
    initdb = shutil.which("initdb") or next(
        (
            p
            for p in ("/usr/lib/postgresql/16/bin/initdb", "/usr/lib/postgresql/15/bin/initdb")
            if os.path.exists(p)
        ),
        None,
    )
    if initdb is None or os.geteuid() == 0:
        pytest.skip(
            "PostgreSQL not tested: no server (set YFORUM_TEST_POSTGRES_URL, or run as a non-root user with initdb)"
        )
    data = tmp_path_factory.mktemp("pg")
    bin_dir = os.path.dirname(initdb)
    port = "54329"
    subprocess.run(
        [initdb, "-D", str(data / "d"), "-A", "trust", "-U", "postgres"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            os.path.join(bin_dir, "pg_ctl"),
            "-D",
            str(data / "d"),
            "-o",
            f"-p {port} -k {data}",
            "-w",
            "start",
        ],
        check=True,
        capture_output=True,
    )
    return f"postgresql+psycopg2://postgres@localhost:{port}/postgres", (
        os.path.join(bin_dir, "pg_ctl"),
        str(data / "d"),
    )


@pytest.fixture
def postgres(tmp_path_factory):
    url, stop = _postgres_url(tmp_path_factory)
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - depends on the environment
        pytest.skip(f"PostgreSQL not tested: cannot connect ({exc})")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    yield engine
    forget(engine)
    engine.dispose()
    if stop:
        subprocess.run([stop[0], "-D", stop[1], "-m", "immediate", "stop"], capture_output=True)


@pytest.mark.integration
def test_postgresql_migrations_reset_and_seq(postgres):
    from sqlalchemy.orm import Session

    from YForum.YServer.classes import models as m

    ids.configure(1, 0)
    assert apply_migrations(postgres) == max(MIGRATIONS)
    assert apply_migrations(postgres) == max(MIGRATIONS)
    with Session(postgres) as s:
        s.add(m.User_mgmt(username="a", email="a@x", password="p", joined_on="r"))
        s.add(m.User_mgmt(username="b", email="b@x", password="p", joined_on="r"))
        s.commit()
        assert [r[0] for r in s.execute(text("SELECT seq FROM user_mgmt ORDER BY seq"))] == [1, 2]
    deleted = reset_experiment(postgres)
    assert deleted["user_mgmt"] == 2
    with postgres.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM emotions")).scalar() == 28
    assert "post" in inspect(postgres).get_table_names()


@pytest.mark.unit
def test_sqlite_engine_helper_is_unaffected_by_the_postgres_tests(tmp_path):
    engine = create_database_engine(DB, tmp_path)
    assert apply_migrations(engine) == max(MIGRATIONS)
    engine.dispose()
