# Provenance: adapted from YDating YDating/YServer/classes/schema_migrations.py (commit 7279981); additive migrations ported from YServerReddit y_server/schema_migrations.py and y_server/__init__.py (the reference checkout is not a git repository: no commit available, see Q-6).
# Changes: registry of three versions (rounds, forum data model, additive reference columns); additive columns and indexes of the reference ported to idempotent helpers over the YForum models; seq upgrade of the F1 rounds table; emotions seed; imports YDating -> YForum; docstring
"""Schema version registry and additive migrations of the YForum database.

``schema_migrations`` records which versions were applied. ``apply_migrations`` is idempotent and runs at server
start, after an experiment reset and after a database change; it

1. creates the tables that are missing (``Base.metadata.create_all``);
2. upgrades a database created by F1 (``rounds`` without ``seq``);
3. adds the columns that the models have and an older database lacks (the additive migrations of the reference:
   moderation fields, comment dedupe columns, ``stress_reward.action``, ``agent_opinion.stubborn``, ...);
4. creates the indexes of the models that are missing (the two partial unique indexes on ``post``, the memory
   indexes);
5. seeds the reference data (emotions);
6. records the versions.

Nothing here drops or rewrites data. Converting a database of the reference (integer ids) is not a migration: it
produces a new database (``YForum/utils/legacy_convert.py``).
"""

import datetime as _dt
from typing import Dict, List, Tuple

from sqlalchemy import Column, Integer, String, inspect, text

from YForum.YServer.classes.models import SEQ_TABLES, Base
from YForum.YServer.classes.seed_data import seed_reference_data

SCHEMA_VERSION = 3


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"

    version = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    applied_at = Column(String(32), nullable=False)


MIGRATIONS = {
    1: "initial schema: rounds (F1)",
    2: "forum data model: the 33 tables of the reference with UUID ids and seq (F2)",
    3: "additive columns and indexes of the reference (moderation, comment dedupe, stress_reward.action, ...)",
}

# Columns the models have and a database created earlier may lack: table -> [(column, DDL after the column name)].
# ``{false}`` is the boolean literal of the dialect. Same columns and defaults as the reference's additive
# migrations (``ensure_moderation_schema``, ``_ensure_image_post_schema``, ``_ensure_comment_dedupe_schema``,
# ``_ensure_memory_schema_evolution``).
ADDITIVE_COLUMNS: Dict[str, List[Tuple[str, str]]] = {
    "post": [
        ("image_post_id", "VARCHAR(36) REFERENCES image_posts (id)"),
        ("dedupe_key", "VARCHAR(64)"),
        ("client_action_id", "VARCHAR(96)"),
        ("moderated", "INTEGER NOT NULL DEFAULT 0"),
        ("is_moderation_comment", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "user_mgmt": [("cover_image", "VARCHAR(400) NOT NULL DEFAULT ''")],
    "stress_reward": [("action", "VARCHAR(64)")],
    "agent_opinion": [("stubborn", "INTEGER NOT NULL DEFAULT 0")],
    "websites": [
        ("fetch_images_from_url", "BOOLEAN DEFAULT {false}"),
        ("fetch_images_timeout", "INTEGER DEFAULT 10"),
    ],
    "images": [("remote_article_id", "INTEGER")],
    "emotions": [("icon", "TEXT")],
    "memory_interaction_events": [
        ("event_text", "TEXT"),
        ("importance", "FLOAT DEFAULT 0.0"),
        ("last_accessed_round", "INTEGER"),
        ("access_count", "INTEGER DEFAULT 0"),
    ],
}


def current_version(engine) -> int:
    """Highest applied version, 0 when the registry does not exist yet."""
    if "schema_migrations" not in inspect(engine).get_table_names():
        return 0
    with engine.connect() as conn:
        value = conn.execute(text("SELECT MAX(version) FROM schema_migrations")).scalar()
    return int(value or 0)


def _columns(engine, table: str) -> set:
    return {c["name"] for c in inspect(engine).get_columns(table)}


def upgrade_f1_rounds(engine) -> bool:
    """Give the ``rounds`` table of an F1 database its ``seq`` (the round number, by day and hour).

    Returns True when the table was upgraded. SQLite cannot add a NOT NULL column to a table with rows, so the table
    is rebuilt in the model's shape; other dialects alter it in place. F1 wrote day and hour from 1; since Q-12 = B the
    table is written from 0 like the reference, so the upgrade also moves them down by one (it runs once, when ``seq``
    is added, so the shift is never applied twice).
    """
    inspector = inspect(engine)
    if not inspector.has_table("rounds") or "seq" in _columns(engine, "rounds"):
        return False
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.execute(text("ALTER TABLE rounds RENAME TO rounds__f1"))
            for index in inspect(conn).get_indexes("rounds__f1"):
                conn.execute(text(f'DROP INDEX IF EXISTS "{index["name"]}"'))
            Base.metadata.tables["rounds"].create(conn)
            conn.execute(
                text(
                    "INSERT INTO rounds (id, day, hour, seq) SELECT id, day - 1, hour - 1, "
                    "ROW_NUMBER() OVER (ORDER BY day, hour) FROM rounds__f1"
                )
            )
            conn.execute(text("DROP TABLE rounds__f1"))
        else:
            conn.execute(text("ALTER TABLE rounds ADD COLUMN seq INTEGER"))
            conn.execute(text("UPDATE rounds SET day = day - 1, hour = hour - 1"))
            conn.execute(
                text(
                    "UPDATE rounds SET seq = ranked.n FROM (SELECT id, ROW_NUMBER() OVER "
                    "(ORDER BY day, hour) AS n FROM rounds) AS ranked WHERE rounds.id = ranked.id"
                )
            )
            conn.execute(text("ALTER TABLE rounds ALTER COLUMN seq SET NOT NULL"))
            conn.execute(text("ALTER TABLE rounds ADD CONSTRAINT uq_rounds_seq UNIQUE (seq)"))
    return True


def add_missing_columns(engine) -> List[str]:
    """Add the columns of ``ADDITIVE_COLUMNS`` that the database lacks; return ``table.column`` of each."""
    added = []
    inspector = inspect(engine)
    false = "FALSE" if engine.dialect.name == "postgresql" else "0"
    for table, columns in ADDITIVE_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        present = _columns(engine, table)
        for name, ddl in columns:
            if name in present:
                continue
            with engine.begin() as conn:
                conn.execute(
                    text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl.format(false=false)}')
                )
            added.append(f"{table}.{name}")
    return added


def create_missing_indexes(engine) -> List[str]:
    """Create the indexes declared by the models that the database lacks; return their names."""
    created = []
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        present = {index["name"] for index in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name not in present:
                index.create(engine)
                created.append(index.name)
    return created


class ForeignDatabaseError(RuntimeError):
    """The database holds the schema of another platform (the YSocial standard one) together with data."""


def _is_foreign_schema(engine) -> bool:
    """True for a database with a ``user_mgmt`` table that is not YForum's (no ``seq``: the YSocial standard schema)."""
    inspector = inspect(engine)
    return inspector.has_table("user_mgmt") and "seq" not in _columns(engine, "user_mgmt")


def replace_foreign_empty_database(engine) -> bool:
    """Drop the tables of an empty database that has the YSocial standard schema, so YForum creates its own.

    A clean YSocial database (copied by a reset or by an older version of the experiment page) has no users and no
    posts; the first server start would otherwise fail with ``no such column: user_mgmt.seq`` at the first
    registration. Raises :class:`ForeignDatabaseError` when it holds users or posts: nothing is deleted then.
    Returns True when the tables were dropped.
    """
    if not _is_foreign_schema(engine):
        return False
    with engine.connect() as conn:
        users = conn.execute(text("SELECT COUNT(*) FROM user_mgmt")).scalar() or 0
        posts = (
            conn.execute(text("SELECT COUNT(*) FROM post")).scalar()
            if inspect(engine).has_table("post")
            else 0
        ) or 0
    if users or posts:
        raise ForeignDatabaseError(
            "the database has the schema of the YSocial standard platform and holds data "
            f"({users} users, {posts} posts): it cannot be used by YForum; use a new experiment or remove the file"
        )
    names = inspect(engine).get_table_names()
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.execute(text("PRAGMA foreign_keys=OFF"))
        for name in names:
            conn.execute(text(f'DROP TABLE IF EXISTS "{name}"'))
    return True


def apply_migrations(engine) -> int:
    """Bring the database to the current schema (idempotent); return the schema version."""
    replace_foreign_empty_database(engine)
    inspector = inspect(engine)
    legacy_rounds = inspector.has_table("rounds") and "seq" not in _columns(engine, "rounds")
    done = current_version(engine)
    if legacy_rounds:
        upgrade_f1_rounds(engine)
    Base.metadata.create_all(engine)
    add_missing_columns(engine)
    create_missing_indexes(engine)
    seed_reference_data(engine)
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    with engine.begin() as conn:
        for version, name in sorted(MIGRATIONS.items()):
            if version > done:
                conn.execute(
                    text(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (:v, :n, :t)"
                    ),
                    {"v": version, "n": name, "t": now},
                )
    return current_version(engine)


assert set(SEQ_TABLES) <= set(Base.metadata.tables) | {"schema_migrations"}
