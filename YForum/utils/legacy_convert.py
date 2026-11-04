"""Convert a database of the reference (integer ids) into a YForum database (UUID ids), F2.

    python -m YForum.utils.legacy_convert SOURCE.db TARGET.db [--merge-duplicate-rounds]

The source is opened read only (SQLite). Every row of every known table is copied; the integer ids become UUIDs with
``legacy_ids.map_reference`` (deterministic and reversible, so the result is the same on every run and the old id can
be read back), the sentinel ``-1`` becomes the string ``'-1'``, and ``seq`` takes the old id (the order the reference
had). Round numbers kept as plain integers by the memory tables stay the same numbers: they are the ``seq`` of the
rounds. The conversion is idempotent: a row whose primary key is already in the target is skipped, so running it twice
changes nothing.

Differences from a plain copy, each one reported in the result:

* a column of the source that the YForum schema does not have is dropped (listed in ``dropped_columns``);
  ``sys_messages.to_round`` of old databases becomes ``duration`` as in the reference's own migration;
* ``recommendations.post_ids`` (``"1|2|3"``) has every id mapped;
* two rounds with the same (day, hour) are an error (Q-8) unless ``merge_duplicate_rounds`` is set, in which case the
  later one is dropped and its references point to the first.
"""

import argparse
import datetime as dt
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import DateTime, create_engine, select
from sqlalchemy.engine import Engine

from YForum.legacy_ids import NO_VALUE, decode_legacy_id, legacy_id, map_reference
from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import apply_migrations
from YForum.YServer.classes.sequences import forget
from YForum.YServer.federation.tables import FederationBase, ensure_tables

BATCH = 2000

# column holding the id of a row of another table (the primary keys are handled separately)
REFERENCES: Dict[str, Dict[str, str]] = {
    "user_mgmt": {"joined_on": "rounds", "left_on": "rounds"},
    "post": {
        "round": "rounds",
        "user_id": "user_mgmt",
        "comment_to": "post",
        "thread_id": "post",
        "news_id": "articles",
        "image_id": "images",
        "image_post_id": "image_posts",
        "shared_from": "post",
    },
    "post_emotions": {"post_id": "post", "emotion_id": "emotions"},
    "post_hashtags": {"post_id": "post", "hashtag_id": "hashtags"},
    "mentions": {"user_id": "user_mgmt", "post_id": "post", "round": "rounds"},
    "reactions": {"round": "rounds", "user_id": "user_mgmt", "post_id": "post"},
    "follow": {"user_id": "user_mgmt", "follower_id": "user_mgmt", "round": "rounds"},
    "simulation_client": {"submitted_round_id": "rounds"},
    "recommendations": {"user_id": "user_mgmt", "round": "rounds"},
    "sys_messages": {"to_uid": "user_mgmt", "from_round": "rounds"},
    "reported": {
        "to_uid": "user_mgmt",
        "to_post": "post",
        "from_uid": "user_mgmt",
        "tid": "rounds",
    },
    "websites": {"last_fetched": "rounds"},
    "articles": {"website_id": "websites", "fetched_on": "rounds"},
    "voting": {"user_id": "user_mgmt", "content_id": "post", "round": "rounds"},
    "agent_opinion": {
        "agent_id": "user_mgmt",
        "tid": "rounds",
        "topic_id": "interests",
        "id_interacted_with": "user_mgmt",
        "id_post": "post",
    },
    "stress_reward": {"uid": "user_mgmt", "tid": "rounds"},
    "agent_custom_features": {"user_id": "user_mgmt"},
    "memory_interaction_events": {
        "actor_user_id": "user_mgmt",
        "target_user_id": "user_mgmt",
        "thread_root_id": "post",
        "target_post_id": "post",
        "actor_post_id": "post",
    },
    "memory_social_cards": {
        "agent_user_id": "user_mgmt",
        "other_user_id": "user_mgmt",
        "last_thread_root_id": "post",
    },
    "memory_thread_cards": {"agent_user_id": "user_mgmt", "thread_root_id": "post"},
    "memory_items": {
        "agent_user_id": "user_mgmt",
        "source_event_id": "memory_interaction_events",
        "thread_root_id": "post",
        "other_user_id": "user_mgmt",
    },
    "user_interest": {"user_id": "user_mgmt", "interest_id": "interests", "round_id": "rounds"},
    "post_topics": {"post_id": "post", "topic_id": "interests"},
    "images": {"article_id": "articles"},
    "article_topics": {"article_id": "articles", "topic_id": "interests"},
    "post_sentiment": {
        "post_id": "post",
        "user_id": "user_mgmt",
        "round": "rounds",
        "topic_id": "interests",
    },
    "post_toxicity": {"post_id": "post"},
    # federation tables (in the metadata of their own)
    "federation_membership": {"user_id": "user_mgmt"},
    "federation_crosspost": {"post_id": "post"},
    "federation_export": {"post_id": "post"},
    "federation_exposure_log": {"viewer_uid": "user_mgmt"},
    "federation_attention": {"user_id": "user_mgmt"},
    "federation_provisioned": {"user_id": "user_mgmt"},
    "federation_quoted": {"post_id": "post"},
}
# primary key column of each table that has an integer id in the reference (default: ``id``)
PRIMARY_KEYS = {"interests": "iid", "voting": "vid"}
# tables whose ``local_id`` depends on ``local_kind`` (``federation_ref``)
KIND_TABLES = {"post": "post", "user": "user_mgmt", "comment": "post"}
# columns holding a list of post ids separated by "|"
ID_LISTS = {("recommendations", "post_ids"): "post"}
# columns of old databases that are replaced (sys_messages.to_round -> duration) and never copied
LEGACY_COLUMNS = {("sys_messages", "to_round")}


class LegacyConversionError(RuntimeError):
    """The source database cannot be converted as it is."""


def primary_key_name(table: str) -> str:
    return PRIMARY_KEYS.get(table, "id")


def _clean(value: Any) -> Any:
    return None if isinstance(value, str) and value.strip() == "" else value


def unmap_value(target: str, value: Any) -> Any:
    """The reference value of a converted id: ``None`` and ``'-1'`` (-> -1) are kept, a UUID gives the old integer."""
    if value is None:
        return None
    if value == NO_VALUE:
        return -1
    decoded = decode_legacy_id(value, [target])
    return decoded[1] if decoded else value


def _id_columns(table: str) -> Dict[str, str]:
    columns = dict(REFERENCES.get(table, {}))
    if table in m.MODEL_TABLES:
        columns[primary_key_name(table)] = table
    return columns


def _open_source(path: Path) -> sqlite3.Connection:
    if not Path(path).is_file():
        raise LegacyConversionError(f"source database not found: {path}")
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def source_tables(conn: sqlite3.Connection) -> List[str]:
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    except sqlite3.DatabaseError as exc:
        raise LegacyConversionError(f"the source is not a readable SQLite database: {exc}") from exc
    return sorted(r[0] for r in rows)


def _duplicate_rounds(conn: sqlite3.Connection) -> Dict[int, int]:
    """Map the id of a round that repeats an earlier (day, hour) to the id of the first one."""
    first: Dict[Tuple[int, int], int] = {}
    alias: Dict[int, int] = {}
    for row in conn.execute("SELECT id, day, hour FROM rounds ORDER BY id"):
        key = (row["day"], row["hour"])
        if key in first:
            alias[row["id"]] = first[key]
        else:
            first[key] = row["id"]
    return alias


def _convert_value(
    table: str, column: str, value: Any, kind: Optional[str], alias: Dict[int, int], mapper=None
) -> Any:
    value = _clean(value)
    if (table, column) in ID_LISTS:
        if value is None:
            return None
        parts = [p for p in str(value).replace(",", "|").split("|") if p.strip()]
        return "|".join(map_reference(ID_LISTS[(table, column)], p, mapper) for p in parts)
    target = _id_columns(table).get(column)
    if table == "federation_ref" and column == "local_id":
        target = KIND_TABLES.get(kind or "post", "post")
    if target is None:
        return value
    if (
        target == "rounds"
        and value is not None
        and not isinstance(value, str)
        and int(value) in alias
    ):
        value = alias[int(value)]
    return map_reference(target, value, mapper)


def _target_tables() -> Dict[str, Any]:
    tables = {t.name: t for t in m.Base.metadata.sorted_tables}
    tables.update({t.name: t for t in FederationBase.metadata.sorted_tables})
    order = list(m.Base.metadata.sorted_tables) + list(FederationBase.metadata.sorted_tables)
    return {t.name: tables[t.name] for t in order}


def convert(
    source: Path,
    target: Engine,
    merge_duplicate_rounds: bool = False,
    fill_nulls: bool = False,
    id_mapper=None,
) -> Dict[str, Any]:
    """Copy ``source`` (a reference database file) into the YForum database behind ``target``.

    A NULL in a column that YForum declares NOT NULL (the shipped file allows it, entry A-8 of the allowlist) and that
    has no default is an error, listing the columns; with ``fill_nulls`` it becomes ``''`` / ``0`` and is counted in
    ``filled_nulls``.

    ``id_mapper(table, old_id)`` replaces the reversible mapping (tests build databases whose ids carry no order).

    Returns a report: per table the rows read, inserted and skipped, the dropped columns and the tables ignored.
    """
    conn = _open_source(source)
    try:
        names = source_tables(conn)
        tables = _target_tables()
        if any(n.startswith("federation_") for n in names):
            ensure_tables(target)
        apply_migrations(target)
        alias: Dict[int, int] = {}
        if "rounds" in names:
            alias = _duplicate_rounds(conn)
            if alias and not merge_duplicate_rounds:
                raise LegacyConversionError(
                    f"rounds {sorted(alias)} repeat the (day, hour) of an earlier round; "
                    "the YForum schema requires one round per (day, hour) (Q-8); "
                    "use merge_duplicate_rounds to merge them into the first"
                )
        report: Dict[str, Any] = {
            "tables": {},
            "dropped_columns": {},
            "ignored_tables": sorted(n for n in names if n not in tables),
            "merged_rounds": dict(alias),
            "filled_nulls": {},
        }
        _check_nulls(conn, tables, names, fill_nulls, report)
        for name, table in tables.items():
            if name not in names:
                continue
            report["tables"][name] = _convert_table(
                conn, target, name, table, alias, report, id_mapper
            )
        forget(target)
        return report
    finally:
        conn.close()


def _is_number(column) -> bool:
    return column.type.python_type in (int, float, bool)


def _check_nulls(conn, tables, names, fill_nulls: bool, report) -> None:
    """NULLs in NOT NULL columns without a default: an error, or counted when ``fill_nulls``."""
    found: Dict[str, Dict[str, int]] = {}
    for name, table in tables.items():
        if name not in names:
            continue
        present = {r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')}
        for column in table.columns:
            if column.nullable or column.default is not None or column.name not in present:
                continue
            if name == "rounds" and column.name == "seq":
                continue
            count = conn.execute(
                f'SELECT COUNT(*) FROM "{name}" WHERE "{column.name}" IS NULL'
            ).fetchone()[0]
            if count:
                found.setdefault(name, {})[column.name] = count
    if found and not fill_nulls:
        detail = "; ".join(
            f"{t}.{c}: {n} row(s)" for t, cols in found.items() for c, n in cols.items()
        )
        raise LegacyConversionError(
            f"NULL in columns that the YForum schema declares NOT NULL ({detail}); "
            "use fill_nulls to store '' / 0 instead"
        )
    report["filled_nulls"] = found


def _convert_table(
    conn, target: Engine, name: str, table, alias, report, mapper=None
) -> Dict[str, int]:
    source_columns = [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')]
    wanted = {c.name for c in table.columns}
    dropped = [c for c in source_columns if c not in wanted and (name, c) not in LEGACY_COLUMNS]
    if dropped:
        report["dropped_columns"][name] = dropped
    keep = [c for c in source_columns if c in wanted]
    pk_name = primary_key_name(name)
    pk_columns = [c.name for c in table.primary_key.columns]
    order = f'"{pk_name}"' if pk_name in source_columns else "rowid"
    with target.connect() as c:
        existing = {tuple(r) for r in c.execute(select(*[table.c[k] for k in pk_columns]))}
    skipped = inserted = read = 0
    batch: List[Dict[str, Any]] = []

    def flush():
        nonlocal inserted
        if batch:
            with target.begin() as cx:
                cx.execute(table.insert(), batch)
            inserted += len(batch)
            batch.clear()

    for row in conn.execute(f'SELECT * FROM "{name}" ORDER BY {order}'):
        read += 1
        values = dict(row)
        if name == "rounds" and values["id"] in alias:
            continue  # merged into the first round of its (day, hour)
        kind = values.get("local_kind")
        out = {c: _convert_value(name, c, values[c], kind, alias, mapper) for c in keep}
        if name == "sys_messages" and "to_round" in source_columns and out.get("duration") is None:
            first, last = values.get("from_round"), values.get("to_round")
            if first is not None and last is not None and last >= first:
                out["duration"] = last - first
        if "seq" in table.c and "seq" not in out and isinstance(values.get(pk_name), int):
            out["seq"] = values[pk_name]
        for column in table.columns:
            if isinstance(column.type, DateTime) and isinstance(out.get(column.name), str):
                out[column.name] = dt.datetime.fromisoformat(out[column.name])
        for column in table.columns:
            if out.get(column.name, 0) is None and not column.nullable and column.default is None:
                out[column.name] = 0 if _is_number(column) else ""
        for column in table.columns:  # NULL for a NOT NULL column that has a default: the default
            if (
                out.get(column.name, 0) is None
                and not column.nullable
                and column.default is not None
            ):
                if column.default.is_scalar:
                    out[column.name] = column.default.arg
                else:
                    del out[column.name]
        key = tuple(out.get(k) for k in pk_columns)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        batch.append(out)
        if len(batch) >= BATCH:
            flush()
    flush()
    return {"read": read, "inserted": inserted, "skipped": skipped}


def row_counts(engine: Engine, tables: Iterable[str]) -> Dict[str, int]:
    from sqlalchemy import func

    known = _target_tables()
    with engine.connect() as c:
        return {
            t: int(c.execute(select(func.count()).select_from(known[t])).scalar()) for t in tables
        }


def check_conversion(source: Path, target: Engine, report: Dict[str, Any]) -> List[str]:
    """Problems found comparing the source with the converted database (empty when equal).

    Row counts per table equal (less the merged rounds) and every id decodes back to the value in the source.
    """
    problems: List[str] = []
    conn = _open_source(source)
    try:
        tables = _target_tables()
        for name, table in tables.items():
            if name not in report["tables"]:
                continue
            expected = report["tables"][name]["read"]
            if name == "rounds":
                expected -= len(report["merged_rounds"])
            (have,) = row_counts(target, [name]).values()
            if have != expected:
                problems.append(f"{name}: {have} rows, expected {expected}")
        # ids read back
        alias = report["merged_rounds"]
        for name, table in tables.items():
            if name not in report["tables"]:
                continue
            id_cols = _id_columns(name)
            pk = primary_key_name(name)
            if pk not in [c.name for c in table.primary_key.columns]:
                continue
            with target.connect() as c:
                rows = {r[0]: dict(r._mapping) for r in c.execute(select(table))}
            for row in conn.execute(f'SELECT * FROM "{name}"'):
                src = dict(row)
                if name == "rounds" and src["id"] in alias:
                    continue
                new = rows.get(map_reference(name, src[pk]) if pk in src else None)
                if new is None:
                    problems.append(f"{name}: row {src.get(pk)} missing")
                    continue
                for column, target_table in id_cols.items():
                    if column not in src or (name, column) in ID_LISTS:
                        continue
                    wanted = src[column]
                    if target_table == "rounds" and isinstance(wanted, int) and wanted in alias:
                        wanted = alias[wanted]
                    if unmap_value(target_table, new[column]) != _clean(wanted):
                        problems.append(
                            f"{name}.{column} of {src.get(pk)}: {new[column]} != {wanted}"
                        )
    finally:
        conn.close()
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path, help="the YForum database file to create or complete")
    parser.add_argument("--merge-duplicate-rounds", action="store_true")
    parser.add_argument(
        "--fill-nulls", action="store_true", help="store '' / 0 for NULL in NOT NULL columns"
    )
    args = parser.parse_args(argv)
    engine = create_engine(f"sqlite:///{args.target}")
    report = convert(args.source, engine, args.merge_duplicate_rounds, args.fill_nulls)
    problems = check_conversion(args.source, engine, report)
    for name, counts in report["tables"].items():
        print(
            f"{name:<28} read {counts['read']:>7} inserted {counts['inserted']:>7} skipped {counts['skipped']:>7}"
        )
    for name, columns in report["dropped_columns"].items():
        print(f"dropped columns of {name}: {', '.join(columns)}")
    for problem in problems:
        print("PROBLEM", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
