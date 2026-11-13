"""Helpers shared by the database tests: a row for every table, the schema of an older database."""

import datetime as _dt
import uuid
from typing import Dict

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, insert, text
from sqlalchemy.types import TypeEngine

from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import ADDITIVE_COLUMNS
from YForum.YServer.classes.sequences import allocator_for
from YForum.YServer.federation.tables import FederationBase

SPECIAL = {
    ("stress_reward", "variable"): "stress",
    ("stress_reward", "type"): "aggregate",
    ("stress_reward", "value"): 0.5,
}


def _value(table: str, column) -> object:
    if (table, column.name) in SPECIAL:
        return SPECIAL[(table, column.name)]
    kind: TypeEngine = column.type
    if column.primary_key and isinstance(kind, String):
        return str(uuid.uuid4())
    if isinstance(kind, Boolean):
        return False
    if isinstance(kind, Integer):
        return 1
    if isinstance(kind, Float) or kind.__class__.__name__ == "REAL":
        return 0.5
    if isinstance(kind, DateTime):
        return _dt.datetime(2026, 1, 1)
    if isinstance(kind, (String, Text)):
        length = getattr(kind, "length", None) or 12
        return (f"{table}.{column.name}-{uuid.uuid4().hex}")[:length]
    raise TypeError(f"no dummy value for {table}.{column.name} ({kind})")


def fill_every_table(engine, federation: bool = False) -> Dict[str, int]:
    """Insert one row into every table of the model (and of the federation); returns the tables written."""
    tables = list(m.Base.metadata.sorted_tables)
    if federation:
        tables += list(FederationBase.metadata.sorted_tables)
    written = {}
    allocator = allocator_for(engine)
    with engine.begin() as conn:
        for table in tables:
            if table.name in ("schema_migrations", "emotions"):
                continue
            row = {}
            for column in table.columns:
                if column.name == "seq" and table.name in m.SEQ_TABLES:
                    row["seq"] = allocator.next(table.name, conn)
                elif column.nullable and not column.primary_key and column.default is None:
                    continue
                else:
                    row[column.name] = _value(table.name, column)
            conn.execute(insert(table).values(**row))
            written[table.name] = 1
    return written


def strip_additive_columns(engine):
    """Take the additive columns and the dedupe indexes away, as in a database of an older version."""
    with engine.begin() as c:
        c.execute(text("DROP INDEX idx_post_comment_action_id_uniq"))
        c.execute(text("DROP INDEX idx_post_comment_dedupe_uniq"))
        c.execute(text("DROP INDEX idx_memory_items_run_agent"))
        c.execute(
            text("DROP INDEX ix_memory_interaction_events_last_accessed_round")
        )  # an indexed column cannot be dropped
        for table, columns in ADDITIVE_COLUMNS.items():
            for name, _ in columns:
                if (table, name) != (
                    "post",
                    "image_post_id",
                ):  # a foreign key column cannot be dropped in SQLite
                    c.execute(text(f'ALTER TABLE "{table}" DROP COLUMN "{name}"'))
