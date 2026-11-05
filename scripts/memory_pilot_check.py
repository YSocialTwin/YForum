#!/usr/bin/env python3
"""The memory tables of a pilot run (gate G9): rows exist, are valid and refer to rows that exist.

    python scripts/memory_pilot_check.py --yforum-db <database_server.db> [--min-events 50]

Checks: events, items and social cards were written; every actor, target and agent is a user, every thread root and target
post is a post; rounds are integers (the clock); importance is in [0, 1]; the first events of an agent carry the
cold-start imprint; every item has an embedding status of ``pending``, ``ready`` or ``failed``; no run id is empty.
Exit 1 on the first group of problems; prints one line per check.
"""

import argparse
import sqlite3
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yforum-db", required=True)
    ap.add_argument("--min-events", type=int, default=50)
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.yforum_db)

    def one(sql):
        return con.execute(sql).fetchone()[0]

    problems = []

    def expect(label, ok, detail=""):
        print(("ok     " if ok else "FAILED ") + label + (f": {detail}" if detail else ""))
        if not ok:
            problems.append(label)

    events = one("select count(*) from memory_interaction_events")
    expect("events written", events >= args.min_events, f"{events} (need {args.min_events})")
    expect("items written", one("select count(*) from memory_items") > 0)
    expect("social cards written", one("select count(*) from memory_social_cards") > 0)
    for table, column, target, key in (
        ("memory_interaction_events", "actor_user_id", "user_mgmt", "id"),
        ("memory_interaction_events", "target_user_id", "user_mgmt", "id"),
        ("memory_interaction_events", "thread_root_id", "post", "id"),
        ("memory_interaction_events", "target_post_id", "post", "id"),
        ("memory_items", "agent_user_id", "user_mgmt", "id"),
        ("memory_items", "other_user_id", "user_mgmt", "id"),
        ("memory_social_cards", "agent_user_id", "user_mgmt", "id"),
        ("memory_social_cards", "other_user_id", "user_mgmt", "id"),
        ("memory_thread_cards", "thread_root_id", "post", "id"),
    ):
        bad = one(
            f"select count(*) from {table} where {column} is not null and {column} not in (select {key} from {target})"
        )
        expect(f"{table}.{column} names rows of {target}", bad == 0, f"{bad} dangling")
    for table in ("memory_interaction_events", "memory_items"):
        bad = one(
            f"select count(*) from {table} where round_id is not null and typeof(round_id) != 'integer'"
        )
        expect(f"{table}.round_id is an integer", bad == 0, f"{bad} not integers")
    bad = one("select count(*) from memory_items where importance < 0 or importance > 1")
    expect("item importance in [0, 1]", bad == 0, f"{bad} out of range")
    bad = one(
        "select count(*) from memory_interaction_events where importance < 0 or importance > 1"
    )
    expect("event importance in [0, 1]", bad == 0, f"{bad} out of range")
    bad = one(
        "select count(*) from memory_items where embedding_status not in ('pending', 'ready', 'failed')"
    )
    expect("embedding status is pending, ready or failed", bad == 0, f"{bad} other")
    imprinted = one(
        "select count(*) from (select actor_user_id, max(importance) m from memory_interaction_events "
        "group by actor_user_id having m >= 0.70)"
    )
    expect(
        "cold-start imprint present",
        imprinted > 0,
        f"{imprinted} agents with an event of importance >= 0.70",
    )
    bad = one(
        "select count(*) from memory_interaction_events where run_id is null or trim(run_id) = ''"
    )
    expect("run ids are not empty", bad == 0)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
