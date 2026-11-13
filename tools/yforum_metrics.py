"""Metrics of a YForum database, with the definitions of ``tools/run_baseline.py`` (the reference's baseline).

``compute_metrics`` reads the server database of a run and returns the same keys as ``baseline-metrics.json`` (minus the
sentiment ones, which need F7), so a run of YForum and the baseline can be compared metric by metric. ``fingerprint``
hashes the whole database content (rows ordered by ``seq`` or primary key, wall-clock columns left out): two runs with
the same seed and one client must give the same fingerprint. ``summarize`` and ``flatten`` are the baseline's.
"""

import hashlib
import math
import sqlite3
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from run_baseline import dist, flatten, gini, summarize  # noqa: E402,F401

NO_VALUE = "-1"
SLOTS = 24
EXCLUDED_TABLES = ("simulation_client", "schema_migrations")  # bookkeeping with wall-clock times


def fingerprint(db_path: Path) -> Tuple[str, Dict[str, int], Dict[str, str]]:
    """sha256 of the content of every table (``simulation_client`` and DATE/TIME columns excluded)."""
    con = sqlite3.connect(str(db_path))
    names = [
        r[0]
        for r in con.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
        )
    ]
    overall = hashlib.sha256()
    counts: Dict[str, int] = {}
    hashes: Dict[str, str] = {}
    for table in names:
        if table in EXCLUDED_TABLES:
            continue
        cols = con.execute(f'pragma table_info("{table}")').fetchall()
        skip = {i for i, c in enumerate(cols) if any(k in (c[2] or "").upper() for k in ("DATE", "TIME"))}
        order = "seq" if any(c[1] == "seq" for c in cols) else "id" if any(c[1] == "id" for c in cols) else "1"
        rows = con.execute(f'select * from "{table}" order by {order}').fetchall()
        digest = hashlib.sha256()
        for row in rows:
            digest.update(repr(tuple(None if i in skip else v for i, v in enumerate(row))).encode())
        counts[table] = len(rows)
        hashes[table] = digest.hexdigest()[:16]
        overall.update(table.encode())
        overall.update(digest.digest())
    con.close()
    return overall.hexdigest(), counts, hashes


def compute_metrics(db_path: Path, n_days: int, n_initial: int) -> Dict[str, Any]:
    con = sqlite3.connect(str(db_path))
    q = lambda sql, *p: con.execute(sql, p).fetchall()  # noqa: E731
    one = lambda sql, *p: con.execute(sql, p).fetchone()[0]  # noqa: E731
    m: Dict[str, Any] = {}

    users = [r[0] for r in q("select id from user_mgmt where username != 'admin' order by seq")]
    m["users_registered"] = len(users)
    m["users_initial"] = n_initial
    m["users_left"] = one(
        "select count(*) from user_mgmt where left_on is not null and username != 'admin'"
    )
    uset = set(users)

    m["posts"] = one("select count(*) from post where comment_to = ?", NO_VALUE)
    m["posts_shares"] = one(
        "select count(*) from post where comment_to = ? and shared_from != ?", NO_VALUE, NO_VALUE
    )
    m["comments"] = one("select count(*) from post where comment_to != ?", NO_VALUE)
    m["moderation_comments"] = one("select count(*) from post where is_moderation_comment = 1")
    m["posts_with_topic"] = one("select count(distinct post_id) from post_topics")
    m["reactions_total"] = one("select count(*) from reactions")
    m["reactions_by_type"] = {
        t: c for t, c in q("select type, count(*) from reactions group by type order by type")
    }
    m["follows"] = one("select count(*) from follow where action = 'follow'")
    m["unfollows"] = one("select count(*) from follow where action = 'unfollow'")
    m["hashtags_distinct"] = one("select count(*) from hashtags")
    m["hashtag_uses"] = one("select count(*) from post_hashtags")
    m["mentions"] = one("select count(*) from mentions")
    m["reports"] = one("select count(*) from reported")
    m["reports_by_type"] = {
        t: c for t, c in q("select type, count(*) from reported group by type order by type")
    }

    parent = {pid: cto for pid, cto in q("select id, comment_to from post")}
    depth_cache: Dict[str, int] = {}

    def depth(pid):
        chain, cur = [], pid
        while cur not in depth_cache:
            p = parent.get(cur)
            if p is None:
                depth_cache[cur] = 1
                break
            if p == NO_VALUE:
                depth_cache[cur] = 0
                break
            chain.append(cur)
            cur = p
            if len(chain) > 10000:
                depth_cache[cur] = 0
                break
        base = depth_cache[cur]
        for c in reversed(chain):
            base += 1
            depth_cache[c] = base
        return depth_cache[pid]

    def root_of(pid):
        cur, steps = pid, 0
        while parent.get(cur, NO_VALUE) not in (NO_VALUE, None) and steps < 10000:
            cur = parent[cur]
            steps += 1
        return cur

    thread_max: Dict[str, int] = {}
    thread_size: Dict[str, int] = {}
    comment_depths: List[int] = []
    for pid, cto in parent.items():
        d = depth(pid)
        r = root_of(pid)
        thread_max[r] = max(thread_max.get(r, 0), d)
        thread_size[r] = thread_size.get(r, 0) + 1
        if cto != NO_VALUE:
            comment_depths.append(d)
    tmax = list(thread_max.values())
    m["threads"] = len(tmax)
    m["thread_depth_avg"] = statistics.fmean(tmax) if tmax else 0.0
    m["thread_depth_max"] = max(tmax) if tmax else 0
    commented = [x for x in tmax if x > 0]
    m["threads_with_comments"] = len(commented)
    m["thread_depth_avg_commented"] = statistics.fmean(commented) if commented else 0.0
    m["comment_depth_avg"] = statistics.fmean(comment_depths) if comment_depths else 0.0
    m["thread_size_avg"] = statistics.fmean(thread_size.values()) if thread_size else 0.0
    m["thread_size_max"] = max(thread_size.values()) if thread_size else 0

    roots_by_user = {u: 0 for u in users}
    comments_by_user = {u: 0 for u in users}
    for uid, cto in q("select user_id, comment_to from post"):
        if uid in uset:
            (roots_by_user if cto == NO_VALUE else comments_by_user)[uid] += 1
    m["posts_per_user"] = dist(roots_by_user.values())
    m["comments_per_user"] = dist(comments_by_user.values())
    m["items_per_user"] = dist([roots_by_user[u] + comments_by_user[u] for u in users])

    rounds = {rid: (day, hour) for rid, day, hour in q("select id, day, hour from rounds")}
    m["rounds_in_db"] = len(rounds)
    kinds = ("posts", "comments", "reactions", "follows", "unfollows", "total")
    pd_ = {k: [0] * n_days for k in kinds}
    ps_ = {k: [0] * SLOTS for k in kinds}

    def bump(kind, rid):
        dh = rounds.get(rid)
        if dh is None or not (0 <= dh[0] < n_days):
            return
        pd_[kind][dh[0]] += 1
        ps_[kind][dh[1]] += 1
        pd_["total"][dh[0]] += 1
        ps_["total"][dh[1]] += 1

    for rid, cto in q("select round, comment_to from post"):
        bump("posts" if cto == NO_VALUE else "comments", rid)
    for (rid,) in q("select round from reactions"):
        bump("reactions", rid)
    for rid, act in q("select round, action from follow"):
        bump("follows" if act == "follow" else "unfollows", rid)
    m["per_day"] = pd_
    m["per_slot"] = ps_
    m["activity_in_window_total"] = sum(pd_["total"])

    authored = {u for u in roots_by_user if roots_by_user[u] or comments_by_user[u]}
    reacted = {r[0] for r in q("select distinct user_id from reactions")} & uset
    followed_actor = {r[0] for r in q("select distinct user_id from follow")} & uset
    active_any = authored | reacted | followed_actor
    m["agents_authored"] = len(authored)
    m["agents_active_any"] = len(active_any)
    m["share_agents_authored"] = len(authored) / len(users) if users else 0.0
    m["share_agents_active_any"] = len(active_any) / len(users) if users else 0.0
    initial = set(users[:n_initial])
    m["share_initial_agents_active_any"] = len(active_any & initial) / max(1, len(initial))

    state: Dict[Tuple[str, str], str] = {}
    for actor, target, act in q("select user_id, follower_id, action from follow order by seq"):
        state[(actor, target)] = act
    indeg = {u: 0 for u in users}
    for (actor, target), act in state.items():
        if act == "follow" and target in indeg:
            indeg[target] += 1
    m["follow_edges_final"] = sum(indeg.values())
    m["follower_in_degree"] = dist(indeg.values())

    texts = [r[0] for r in q("select tweet from post")]
    m["distinct_texts"] = len(set(texts))
    m["distinct_text_share"] = len(set(texts)) / len(texts) if texts else None
    con.close()
    return m
