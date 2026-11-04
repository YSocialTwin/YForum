# Provenance: adapted from YDating YDating/YServer/classes/schema_migrations.py (commit 7279981).
# Changes: registry reduced to version 1 (rounds); imports YDating -> YForum; docstring
"""Schema version registry of the YForum database.

``schema_migrations`` records which versions were applied. Version 1 is the F1 schema (the clock) created by
``Base.metadata.create_all``; later phases append a migration (F2 adds the forum data model).
"""

import datetime as _dt

from sqlalchemy import Column, Integer, String, inspect, text

from YForum.YServer.classes.models import Base

SCHEMA_VERSION = 1


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"

    version = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    applied_at = Column(String(32), nullable=False)


MIGRATIONS = {
    1: "initial schema: rounds (F1)",
}

# DDL that ``create_all`` cannot apply to a table that already exists, by version
DDL = {}


def current_version(engine) -> int:
    """Highest applied version, 0 when the registry does not exist yet."""
    if "schema_migrations" not in inspect(engine).get_table_names():
        return 0
    with engine.connect() as conn:
        value = conn.execute(text("SELECT MAX(version) FROM schema_migrations")).scalar()
    return int(value or 0)


def apply_migrations(engine) -> int:
    """Create missing tables and record every migration not yet registered; return the version."""
    Base.metadata.create_all(engine)
    done = current_version(engine)
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    with engine.begin() as conn:
        for version, name in sorted(MIGRATIONS.items()):
            if version > done:
                for statement in DDL.get(version, ()):
                    conn.execute(text(statement))
                conn.execute(
                    text(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (:v, :n, :t)"
                    ),
                    {"v": version, "n": name, "t": now},
                )
    return current_version(engine)
