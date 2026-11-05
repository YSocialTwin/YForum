#!/usr/bin/env python3
"""Exports the threads of the F6 pilot for the blind reading (``docs/pilot.md``).

    python tools/pilot_export.py --yforum-db DIR/database_server.db --reference-db RUN/server.db --out OUT [--n 20] [--seed 1]

Takes ``n`` threads from each database (a thread is a root post with its comments; threads with comments first, then by
size), writes them shuffled together as ``OUT/blind_threads.md`` (labels T01..T40, authors renamed A, B, C per thread,
no ids, rounds or database traces) and ``OUT/blind_key.json`` (label -> source), which the person opens only after
reading. The two databases have the same ``post`` and ``user_mgmt`` columns, so one reader serves both.
"""

import argparse
import json
import random
import sqlite3
from pathlib import Path
from typing import Dict, List

NO_VALUE = "-1"


def load_threads(db: Path) -> List[List[dict]]:
    con = sqlite3.connect(str(db))
    names = dict(con.execute("select id, username from user_mgmt"))
    rows = con.execute(
        "select id, user_id, comment_to, thread_id, tweet from post where shared_from = ? order by rowid",
        (NO_VALUE,),
    ).fetchall()
    con.close()
    parent = {r[0]: r[2] for r in rows}
    threads: Dict[str, List[dict]] = {}
    for pid, uid, cto, tid, text in rows:
        root = pid if cto == NO_VALUE else (tid if tid not in (None, NO_VALUE) else cto)
        threads.setdefault(str(root), []).append(
            {"id": pid, "user": names.get(uid, str(uid)), "parent": cto, "text": text}
        )
    for items in threads.values():
        for item in items:
            depth, cur = 0, item["parent"]
            while cur != NO_VALUE and cur in parent and depth < 50:
                depth, cur = depth + 1, parent[cur]
            item["depth"] = depth
    return list(threads.values())


def pick(threads: List[List[dict]], n: int, rng: random.Random) -> List[List[dict]]:
    with_comments = [t for t in threads if len(t) > 1]
    rest = [t for t in threads if len(t) == 1]
    rng.shuffle(with_comments)
    rng.shuffle(rest)
    return (with_comments + rest)[:n]


def render(label: str, thread: List[dict]) -> str:
    alias: Dict[str, str] = {}
    lines = [f"## {label}", ""]
    for item in thread:
        who = alias.setdefault(
            item["user"], chr(ord("A") + len(alias) % 26) + (str(len(alias) // 26 or ""))
        )
        text = " ".join((item["text"] or "").split())
        lines.append(f"{'  ' * min(item['depth'], 6)}- {who}: {text}")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yforum-db", required=True)
    ap.add_argument("--reference-db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    rng = random.Random(args.seed)
    chosen = [("yforum", t) for t in pick(load_threads(Path(args.yforum_db)), args.n, rng)] + [
        ("reference", t) for t in pick(load_threads(Path(args.reference_db)), args.n, rng)
    ]
    rng.shuffle(chosen)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    key, parts = {}, ["# Letture alla cieca: quale thread viene da YForum?", ""]
    for i, (source, thread) in enumerate(chosen, 1):
        label = f"T{i:02d}"
        key[label] = {"source": source, "posts": len(thread)}
        parts.append(render(label, thread))
    (out / "blind_threads.md").write_text("\n".join(parts), encoding="utf-8")
    (out / "blind_key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print(f"{len(chosen)} threads written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
