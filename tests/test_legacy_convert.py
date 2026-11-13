"""F2: converting databases of the reference (integer ids) to the YForum schema.

Row counts per table are equal, the id mapping is deterministic and reversible (every converted id decodes back to the
source integer), and a second conversion changes nothing. The synthetic database is built from the frozen reference
schema; the real ones (``small.db``, the clean file) run when the reference checkout is available.
"""

import shutil
import sqlite3

import pytest
from sqlalchemy import create_engine, text

from tests.conftest import reference_dbs, reference_root
from tests.refdb import create_reference_db, populate
from YForum.legacy_ids import legacy_id
from YForum.utils import legacy_convert as lc
from YForum.YServer.classes.sequences import forget

pytestmark = pytest.mark.integration


@pytest.fixture
def synthetic(tmp_path):
    path = tmp_path / "ref.db"
    conn = create_reference_db(path)
    counts = populate(conn)
    conn.close()
    return path, counts


def _engine(tmp_path, name="yf.db"):
    return create_engine(f"sqlite:///{tmp_path / name}")


def _count(engine, table):
    with engine.connect() as c:
        return c.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar()


def test_synthetic_database_row_counts_and_ids(synthetic, tmp_path):
    path, counts = synthetic
    assert counts["post"] == 60 and counts["user_mgmt"] == 12  # the fixture is not empty
    engine = _engine(tmp_path)
    report = lc.convert(path, engine)
    assert lc.check_conversion(path, engine, report) == []
    for table, n in counts.items():
        if table in report["ignored_tables"] or table == "sqlite_sequence":
            continue
        assert _count(engine, table) == n, table
    assert report["dropped_columns"] == {}
    forget(engine)


def test_ids_are_the_legacy_uuids_seq_is_the_old_id_and_the_sentinel_is_kept(synthetic, tmp_path):
    path, _ = synthetic
    engine = _engine(tmp_path)
    lc.convert(path, engine)
    src = sqlite3.connect(path)
    rows = src.execute(
        "SELECT id, comment_to, shared_from, user_id, round FROM post ORDER BY id"
    ).fetchall()
    with engine.connect() as c:
        got = {
            r[0]: r
            for r in c.execute(
                text("SELECT id, comment_to, shared_from, user_id, round, seq FROM post")
            )
        }
    for pid, comment_to, shared_from, user_id, rnd in rows:
        row = got[legacy_id("post", pid)]
        assert row[5] == pid  # seq: the order the reference had
        assert row[1] == ("-1" if comment_to == -1 else legacy_id("post", comment_to))
        assert row[2] == ("-1" if shared_from == -1 else legacy_id("post", shared_from))
        assert row[3] == legacy_id("user_mgmt", user_id) and row[4] == legacy_id("rounds", rnd)
    # the memory tables keep round numbers as integers (they are rounds.seq)
    with engine.connect() as c:
        assert c.execute(
            text("SELECT round_id FROM memory_interaction_events ORDER BY seq")
        ).scalars().all() == [1, 2, 3, 4, 5]
        assert (
            c.execute(text("SELECT post_ids FROM recommendations")).scalars().first().count("|")
            == 4
        )
        assert all(
            "-" in v
            for v in c.execute(text("SELECT post_ids FROM recommendations"))
            .scalars()
            .first()
            .split("|")
        )
    forget(engine)


def test_the_conversion_is_deterministic(synthetic, tmp_path):
    path, _ = synthetic
    dumps = []
    for name in ("a.db", "b.db"):
        engine = _engine(tmp_path, name)
        lc.convert(path, engine)
        with engine.connect() as c:
            dumps.append(
                [
                    tuple(r)
                    for r in c.execute(
                        text("SELECT id, user_id, round, comment_to, seq FROM post ORDER BY seq")
                    )
                ]
            )
        forget(engine)
    assert dumps[0] == dumps[1] and len(dumps[0]) == 60


def test_second_conversion_changes_nothing(synthetic, tmp_path):
    path, counts = synthetic
    engine = _engine(tmp_path)
    first = lc.convert(path, engine)
    second = lc.convert(path, engine)
    assert sum(t["inserted"] for t in first["tables"].values()) > 0
    assert sum(t["inserted"] for t in second["tables"].values()) == 0
    assert lc.check_conversion(path, engine, second) == []
    forget(engine)


def test_new_rows_continue_after_the_converted_seq(synthetic, tmp_path):
    from sqlalchemy.orm import Session

    from YForum.YServer.classes import models as m

    path, _ = synthetic
    engine = _engine(tmp_path)
    lc.convert(path, engine)
    with Session(engine) as s:
        post = m.Post(tweet="new", round=legacy_id("rounds", 1), user_id=legacy_id("user_mgmt", 1))
        s.add(post)
        s.commit()
        assert post.seq == 61
    forget(engine)


def test_duplicate_rounds_are_an_error_unless_merged(synthetic, tmp_path):
    path, _ = synthetic
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO rounds (id, day, hour) VALUES (99, 0, 0)")
    conn.execute("UPDATE post SET round = 99 WHERE id = 1")
    conn.commit()
    conn.close()
    with pytest.raises(lc.LegacyConversionError, match="one round per"):
        lc.convert(path, _engine(tmp_path, "x.db"))
    engine = _engine(tmp_path, "y.db")
    report = lc.convert(path, engine, merge_duplicate_rounds=True)
    assert report["merged_rounds"] == {99: 1}
    assert _count(engine, "rounds") == 12
    with engine.connect() as c:
        assert c.execute(text("SELECT round FROM post WHERE seq = 1")).scalar() == legacy_id(
            "rounds", 1
        )
    assert lc.check_conversion(path, engine, report) == []
    forget(engine)


def test_old_sys_messages_to_round_becomes_duration(synthetic, tmp_path):
    path, _ = synthetic
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE sys_messages ADD COLUMN to_round INTEGER")
    conn.execute("UPDATE sys_messages SET duration = NULL, to_round = 7, from_round = 3")
    conn.commit()
    conn.close()
    engine = _engine(tmp_path)
    report = lc.convert(path, engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT duration FROM sys_messages")).scalar() == 4
    assert "sys_messages" not in report["dropped_columns"]
    forget(engine)


def test_unknown_columns_are_reported_not_lost_silently(synthetic, tmp_path):
    path, _ = synthetic
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE post ADD COLUMN created_at TEXT")
    conn.commit()
    conn.close()
    engine = _engine(tmp_path)
    report = lc.convert(path, engine)
    assert report["dropped_columns"] == {"post": ["created_at"]}
    forget(engine)


def test_unreadable_source_is_a_clear_error(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 100)
    with pytest.raises(lc.LegacyConversionError, match="not a readable SQLite"):
        lc.convert(bad, _engine(tmp_path))
    with pytest.raises(lc.LegacyConversionError, match="not found"):
        lc.convert(tmp_path / "none.db", _engine(tmp_path, "z.db"))


def test_main_prints_the_counts_and_returns_zero(synthetic, tmp_path, capsys):
    path, _ = synthetic
    assert lc.main([str(path), str(tmp_path / "out.db")]) == 0
    assert "post" in capsys.readouterr().out


# --------------------------------------------------------------------------------------- real databases


def _real(name):
    path = reference_dbs() / name
    if not path.is_file():
        pytest.skip(f"{name} not available (set YFORUM_REF_DBS)")
    return path


def test_small_db_converts(tmp_path):
    source = tmp_path / "small.db"
    shutil.copyfile(_real("small.db"), source)
    engine = _engine(tmp_path)
    report = lc.convert(source, engine)
    assert lc.check_conversion(source, engine, report) == []
    again = lc.convert(source, engine)
    assert sum(t["inserted"] for t in again["tables"].values()) == 0
    forget(engine)


def test_dummy_db_is_reported_when_it_is_corrupt(tmp_path):
    source = tmp_path / "dummy.db"
    shutil.copyfile(_real("dummy.db"), source)
    try:
        sqlite3.connect(source).execute("PRAGMA integrity_check").fetchall()
        corrupt = False
    except sqlite3.DatabaseError:
        corrupt = True
    if not corrupt:
        engine = _engine(tmp_path)
        report = lc.convert(source, engine)
        assert lc.check_conversion(source, engine, report) == []
        forget(engine)
        return
    with pytest.raises(lc.LegacyConversionError):
        lc.convert(source, _engine(tmp_path))


def test_clean_database_with_generated_rows_converts(tmp_path):
    clean = reference_root() / "YServerReddit" / "data_schema" / "database_clean_server.db"
    if not clean.is_file():
        pytest.skip("YServerReddit is not checked out (set YFORUM_REF_ROOT)")
    source = tmp_path / "clean.db"
    shutil.copyfile(clean, source)
    conn = sqlite3.connect(source)
    # the clean file has the 22 older tables; fill the ones the generator knows
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    sub = create_reference_db(tmp_path / "gen.db", federation=False)
    populate(sub)
    for table in sorted(tables - {"sqlite_sequence"}):
        conn.execute(f'DELETE FROM "{table}"')
    for table in sorted(tables - {"sqlite_sequence"}):
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]
        gen_cols = {r[1] for r in sub.execute(f'PRAGMA table_info("{table}")')}
        use = [c for c in cols if c in gen_cols]
        rows = sub.execute(
            f'SELECT {", ".join(chr(34) + c + chr(34) for c in use)} FROM "{table}"'
        ).fetchall()
        for row in rows:
            conn.execute(
                f'INSERT INTO "{table}" ({", ".join(chr(34) + c + chr(34) for c in use)}) VALUES ({", ".join("?" for _ in use)})',
                row,
            )
    conn.commit()
    conn.close()
    engine = _engine(tmp_path)
    report = lc.convert(source, engine)
    assert lc.check_conversion(source, engine, report) == []
    assert report["tables"]["post"]["inserted"] == 60
    forget(engine)
