#!/usr/bin/env python3
"""Compare the schema of a YForum database with the reference's and classify every difference (F2).

    python scripts/schema_diff.py                       # a fresh YForum database against the three reference schemas
    python scripts/schema_diff.py --target clean        # only the shipped clean file
    python scripts/schema_diff.py --ref-db small.db     # against a real reference database (read only)
    python scripts/schema_diff.py --yforum-db x.db      # an existing YForum database instead of a fresh one
    python scripts/schema_diff.py --json                # machine-readable

Reference schemas (``tests/parity/ref_schema/*.json``, frozen by ``tools/gen_ref_schema.py``):

* ``clean``                ``data_schema/database_clean_server.db`` as shipped;
* ``migrated``             after the start-up migrations and ``create_all`` of the reference (what a running server holds);
* ``migrated_federation``  ``migrated`` plus the federation tables.

Each difference (table, column, type, nullability, length, primary key, foreign key, unique constraint, index, check
constraint) is matched against the rules of ``tests/parity/schema_allowlist.md`` (``RULES`` below: one function per
numbered entry). A difference that no rule accepts is not allowed and makes the exit code 1. Every rule must be both
documented in the allowlist file and used by at least one difference, and the reverse: ``tests/test_schema_diff.py``
checks it, so the list the person approves is exactly the list the tool applies.

Types are compared as logical types (integer, real, string, boolean, datetime); lengths and names of indexes and
constraints are compared only where they carry meaning (see ``diff_tables``).
"""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from sqlalchemy import create_engine  # noqa: E402

from YForum.utils.schema_snapshot import snapshot  # noqa: E402

REF_DIR = REPO / "tests" / "parity" / "ref_schema"
ALLOWLIST = REPO / "tests" / "parity" / "schema_allowlist.md"
TARGETS = ("clean", "migrated", "migrated_federation")  # "real": a database given with --ref-db

Diff = Dict[str, Any]


# --------------------------------------------------------------------------------------- comparison


def _sig_index(index: Dict[str, Any]):
    return (tuple(index["columns"]), bool(index["unique"]), index.get("where"))


def _sig_fk(fk: Dict[str, Any]):
    return (tuple(fk["columns"]), fk["ref_table"], tuple(fk["ref_columns"]))


def _sig_check(check: Dict[str, Any]):
    return check["sqltext"]


def diff_tables(reference: Dict[str, Any], yforum: Dict[str, Any]) -> List[Diff]:
    """Every difference between two snapshots (``tables`` mappings); the reference is side A, YForum side B."""
    diffs: List[Diff] = []

    def add(kind: str, table: str, column: Optional[str] = None, **detail):
        diffs.append({"kind": kind, "table": table, "column": column, **detail})

    for table in sorted(set(reference) | set(yforum)):
        if table not in yforum:
            add("table_missing", table)
            continue
        if table not in reference:
            add("table_extra", table)
            continue
        ref, new = reference[table], yforum[table]
        for column in sorted(set(ref["columns"]) | set(new["columns"])):
            if column not in new["columns"]:
                add("column_missing", table, column, ref=ref["columns"][column]["type"])
                continue
            if column not in ref["columns"]:
                add("column_extra", table, column, new=new["columns"][column]["type"])
                continue
            a, b = ref["columns"][column], new["columns"][column]
            if a["logical"] != b["logical"] and "unknown" not in (a["logical"], b["logical"]):
                add("column_type", table, column, ref=a["logical"], new=b["logical"])
            if a["nullable"] != b["nullable"]:
                add("column_nullable", table, column, ref=a["nullable"], new=b["nullable"])
            # a length is compared when the reference declares one (the shipped file mostly says TEXT);
            # a limit that YForum adds to a TEXT column is reported as "column_length_added"
            if a["length"] is not None and a["length"] != b["length"]:
                add("column_length", table, column, ref=a["length"], new=b["length"])
            elif a["length"] is None and b["length"] is not None and a["logical"] == "string":
                add("column_length_added", table, column, new=b["length"])
        if ref["primary_key"] != new["primary_key"]:
            add("primary_key", table, ref=ref["primary_key"], new=new["primary_key"])
        _set_diff(
            add,
            "fk",
            table,
            {_sig_fk(f) for f in ref["foreign_keys"]},
            {_sig_fk(f) for f in new["foreign_keys"]},
        )
        _set_diff(
            add,
            "unique",
            table,
            {tuple(u["columns"]) for u in ref["unique"]},
            {tuple(u["columns"]) for u in new["unique"]},
        )
        _set_diff(
            add,
            "index",
            table,
            {_sig_index(i) for i in ref["indexes"]},
            {_sig_index(i) for i in new["indexes"]},
        )
        _set_diff(
            add,
            "check",
            table,
            {_sig_check(c) for c in ref["checks"]},
            {_sig_check(c) for c in new["checks"]},
        )
    return diffs


def _set_diff(add: Callable, name: str, table: str, ref: set, new: set) -> None:
    for item in sorted(ref - new, key=repr):
        add(f"{name}_missing", table, item=item)
    for item in sorted(new - ref, key=repr):
        add(f"{name}_extra", table, item=item)


# ------------------------------------------------------------------------------------------ rules
# One function per entry of tests/parity/schema_allowlist.md. A rule gets the difference, the reference table and the
# YForum table (snapshot dicts) and returns True when the entry covers it. Rule ids are the entry numbers.

RULES: Dict[str, Callable[..., bool]] = {}
RULE_TARGETS: Dict[str, Optional[tuple]] = {}


def rule(rule_id: str, targets: Optional[tuple] = None):
    """Register a rule; ``targets`` limits it to some reference schemas (None: all)."""

    def decorate(function):
        RULES[rule_id] = function
        RULE_TARGETS[rule_id] = targets
        return function

    return decorate


def classify(
    diffs: List[Diff], target: str, reference: Dict[str, Any], yforum: Dict[str, Any]
) -> None:
    """Set ``rule`` on every difference that an entry covers (``None`` otherwise)."""
    for diff in diffs:
        diff["rule"] = None
        for rule_id, function in RULES.items():
            scope = RULE_TARGETS[rule_id]
            if scope is not None and target not in scope:
                continue
            if function(
                diff, reference.get(diff["table"]), yforum.get(diff["table"]), reference, yforum
            ):
                diff["rule"] = rule_id
                break


# RULES-BEGIN
@rule("A-1")
def _ids_are_uuid_strings(diff, ref, new, *_):
    """id columns and every column that holds an id (including round references): integer -> string."""
    if diff["kind"] != "column_type" or diff["ref"] != "integer" or diff["new"] != "string":
        return False
    return new["columns"][diff["column"]]["length"] == 36  # VARCHAR(36), the UUID text form


@rule("A-2")
def _seq_additions(diff, ref, new, *_):
    """``seq``: server-assigned order column (integer, NOT NULL, unique) on the tables of ``SEQ_TABLES``."""
    from YForum.YServer.classes.models import SEQ_TABLES

    if diff["table"] not in SEQ_TABLES:
        return False
    if diff["kind"] == "column_extra":
        return diff["column"] == "seq" and diff["new"] == "INTEGER"
    return diff["kind"] == "unique_extra" and list(diff["item"]) == ["seq"]


@rule("A-3")
def _rounds_day_hour_unique(diff, ref, new, *_):
    return (
        diff["kind"] == "unique_extra"
        and diff["table"] == "rounds"
        and list(diff["item"]) == ["day", "hour"]
    )


@rule("A-4")
def _registry_table(diff, ref, new, *_):
    return diff["kind"] == "table_extra" and diff["table"] == "schema_migrations"


@rule("A-5", targets=("clean", "real"))
def _tables_made_by_create_all(diff, ref, new, *_):
    """Tables the reference adds at start-up (``create_all``); the shipped clean file does not have them."""
    return diff["kind"] == "table_extra" and diff["table"] != "schema_migrations"


@rule("A-6")
def _website_image_columns(diff, ref, new, *_):
    return (
        diff["kind"] == "column_extra"
        and diff["table"] == "websites"
        and diff["column"] in ("fetch_images_from_url", "fetch_images_timeout")
    )


@rule("A-7")
def _length_on_text_columns(diff, ref, new, *_):
    return diff["kind"] == "column_length_added"


@rule("A-8")
def _stricter_nullability(diff, ref, new, *_):
    return diff["kind"] == "column_nullable" and diff["ref"] is True and diff["new"] is False


@rule("A-9")
def _looser_nullability(diff, ref, new, *_):
    listed = {
        ("post_sentiment", "is_post"),
        ("post_sentiment", "is_comment"),
        ("post_sentiment", "is_reaction"),
        ("post_toxicity", "toxicity"),
        ("user_mgmt", "is_page"),
        ("user_mgmt", "round_actions"),
    }
    return (
        diff["kind"] == "column_nullable"
        and diff["ref"] is False
        and diff["new"] is True
        and (diff["table"], diff["column"]) in listed
    )


@rule("A-10")
def _round_columns_have_no_foreign_key(diff, ref, new, *_):
    return diff["kind"] == "fk_missing" and list(diff["item"][1:2]) == ["rounds"]


@rule("A-11")
def _post_topics_foreign_key_target(diff, ref, new, *_):
    if diff["table"] != "post_topics" or not diff["kind"].startswith("fk_"):
        return False
    return list(diff["item"][0]) == ["topic_id"] and diff["item"][1] == "interests"


@rule("A-12")
def _foreign_keys_of_models_only(diff, ref, new, *_):
    if diff["kind"] != "fk_extra":
        return False
    return (diff["table"], tuple(diff["item"][0])) in {
        ("post", ("image_post_id",)),
        ("voting", ("content_id",)),
    }


@rule("A-13")
def _article_topics_unique(diff, ref, new, *_):
    return diff["kind"] == "unique_missing" and diff["table"] == "article_topics"


@rule("A-14")
def _memory_indexes_end_with_seq(diff, ref, new, *_):
    if diff["table"] not in ("memory_interaction_events", "memory_items") or not diff[
        "kind"
    ].startswith("index_"):
        return False
    columns = list(diff["item"][0])
    return columns[-1] in ("id", "seq")


@rule("A-15")
def _dedupe_indexes_use_the_string_sentinel(diff, ref, new, *_):
    if diff["table"] != "post" or not diff["kind"].startswith("index_"):
        return False
    columns, unique, where = diff["item"]
    return bool(unique) and (where or "").replace("'", "") in (
        "comment_to <> -1 AND dedupe_key IS NOT NULL",
        "client_action_id IS NOT NULL",
    )


@rule("A-16", targets=("clean", "real"))
def _columns_added_by_reference_migrations(diff, ref, new, *_):
    """Additive columns the reference migrations add to the shipped file (post moderation, cover image)."""
    return diff["kind"] == "column_extra" and (diff["table"], diff["column"]) in {
        ("post", "is_moderation_comment"),
        ("post", "moderated"),
        ("user_mgmt", "cover_image"),
    }


@rule("A-18")
def _sentinel_column_without_foreign_key(diff, ref, new, *_):
    return (
        diff["kind"] == "fk_missing"
        and diff["table"] == "agent_opinion"
        and list(diff["item"][0]) == ["id_post"]
    )


@rule("A-19")
def _recommender_indexes(diff, ref, new, *_):
    """The non-unique indexes of ``PERFORMANCE_INDEXES`` (Q-28): the server creates them at start-up."""
    from YForum.YServer.repositories.sql_recsys import PERFORMANCE_INDEXES

    if diff["kind"] != "index_extra":
        return False
    columns, unique, where = diff["item"]
    return (
        not unique
        and where is None
        and (diff["table"], tuple(columns))
        in {(table, tuple(cols)) for _, table, cols in PERFORMANCE_INDEXES}
    )


@rule("A-17")
def _user_unique_constraints(diff, ref, new, *_):
    return (
        diff["kind"] == "unique_extra"
        and diff["table"] == "user_mgmt"
        and list(diff["item"]) in (["email"], ["username"])
    )


# RULES-END


# ---------------------------------------------------------------------------------------- reporting


def describe(diff: Diff) -> str:
    where = diff["table"] + (f".{diff['column']}" if diff.get("column") else "")
    extra = {k: v for k, v in diff.items() if k not in ("kind", "table", "column", "rule")}
    return f"{diff['kind']:<20} {where:<45} {json.dumps(extra, sort_keys=True, default=str)}"


def load_reference(target: str) -> Dict[str, Any]:
    return json.loads((REF_DIR / f"{target}.json").read_text(encoding="utf-8"))["tables"]


def build_yforum_snapshot(federation: bool) -> Dict[str, Any]:
    """Create a fresh YForum database in a temporary folder and describe it."""
    from YForum.YServer.classes.schema_migrations import apply_migrations
    from YForum.YServer.federation.tables import ensure_tables
    from YForum.YServer.repositories.sql_recsys import ensure_performance_indexes

    with tempfile.TemporaryDirectory(prefix="yforum_schema_") as tmp:
        engine = create_engine(f"sqlite:///{Path(tmp) / 'yforum.db'}")
        apply_migrations(engine)
        if federation:
            ensure_tables(engine)
        ensure_performance_indexes(engine)  # what the server does at start-up (A-19)
        data = snapshot(engine)["tables"]
        engine.dispose()
    return data


def compare(
    target: str,
    reference: Dict[str, Any],
    yforum: Dict[str, Any],
    only_tables: Optional[set] = None,
) -> List[Diff]:
    """Differences of one target, classified."""
    if only_tables is not None:
        reference = {t: v for t, v in reference.items() if t in only_tables}
        yforum = {t: v for t, v in yforum.items() if t in only_tables}
    diffs = diff_tables(reference, yforum)
    classify(diffs, target, reference, yforum)
    return diffs


def run(targets, ref_db: Optional[Path], yforum_db: Optional[Path]) -> Dict[str, List[Diff]]:
    results: Dict[str, List[Diff]] = {}
    for target in targets:
        federation = target == "migrated_federation"
        if yforum_db is not None:
            yforum = snapshot(create_engine(f"sqlite:///{yforum_db}"))["tables"]
        else:
            yforum = build_yforum_snapshot(federation)
        if ref_db is not None:
            reference = snapshot(create_engine(f"sqlite:///{ref_db}"))["tables"]
            only = None
        else:
            reference, only = load_reference(target), None
        results[target] = compare(target, reference, yforum, only)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--target", choices=TARGETS + ("all",), default="all")
    parser.add_argument(
        "--ref-db",
        type=Path,
        help="a reference database file to compare with instead of a snapshot",
    )
    parser.add_argument(
        "--yforum-db", type=Path, help="an existing YForum database instead of a fresh one"
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--quiet", action="store_true", help="print only the summary")
    args = parser.parse_args(argv)
    targets = TARGETS if args.target == "all" else (args.target,)
    if args.ref_db is not None and args.target == "all":
        targets = ("real",)
    results = run(targets, args.ref_db, args.yforum_db)
    not_allowed = sum(1 for diffs in results.values() for d in diffs if d["rule"] is None)
    if args.json:
        print(json.dumps(results, indent=1, sort_keys=True, default=str))
    else:
        for target, diffs in results.items():
            allowed = [d for d in diffs if d["rule"]]
            bad = [d for d in diffs if not d["rule"]]
            print(
                f"== {target}: {len(diffs)} differences, {len(allowed)} allowed, {len(bad)} not allowed"
            )
            by_rule: Dict[str, int] = {}
            for d in allowed:
                by_rule[d["rule"]] = by_rule.get(d["rule"], 0) + 1
            for rule_id in sorted(by_rule, key=lambda r: (len(r), r)):
                print(f"   {rule_id}: {by_rule[rule_id]}")
            if not args.quiet:
                for d in bad:
                    print("   NOT ALLOWED  " + describe(d))
        print(f"not allowed in total: {not_allowed}")
    return 1 if not_allowed else 0


if __name__ == "__main__":
    sys.exit(main())
