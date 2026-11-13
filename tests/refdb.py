"""A reference-schema database (integer ids) with data, built without the reference code.

``create_reference_db`` makes the tables from the frozen reference schema (``tests/parity/ref_schema``); ``populate``
fills them with a small, consistent social network (users, rounds, posts, comments, shares, reactions, follows,
mentions, hashtags, topics, sentiment, news, votes, recommendations, memory, federation, ...) that includes every
reference quirk the conversion must keep: the ``-1`` sentinel, ``NULL`` references, a ``post_ids`` list with ``|``.
Deterministic for a given ``seed``. Used by the migration tests and the YWeb compatibility tests.
"""

import json
import random
import sqlite3
import uuid
from pathlib import Path
from typing import Dict, List

from YForum.YServer.classes.seed_data import EMOTIONS

SNAPSHOT = (
    Path(__file__).resolve().parent.parent
    / "tests"
    / "parity"
    / "ref_schema"
    / "migrated_federation.json"
)


def _ddl(name: str, table: dict) -> str:
    parts: List[str] = []
    single = len(table["primary_key"]) == 1
    for column, info in sorted(table["columns"].items()):
        kind = info["type"] + (f"({info['length']})" if info["length"] else "")
        text = f'"{column}" {kind}'
        if not info["nullable"]:
            text += " NOT NULL"
        if single and column == table["primary_key"][0]:
            text += " PRIMARY KEY"
        parts.append(text)
    if not single:
        parts.append("PRIMARY KEY (" + ", ".join(f'"{c}"' for c in table["primary_key"]) + ")")
    return f'CREATE TABLE "{name}" (' + ", ".join(parts) + ")"


def create_reference_db(path: Path, federation: bool = True) -> sqlite3.Connection:
    tables = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["tables"]
    conn = sqlite3.connect(str(path))
    for name, table in sorted(tables.items()):
        if name.startswith("federation_") and not federation:
            continue
        conn.execute(_ddl(name, table))
    conn.commit()
    return conn


def _insert(conn: sqlite3.Connection, table: str, rows: List[Dict]) -> None:
    for row in rows:
        names = list(row)
        conn.execute(
            f'INSERT INTO "{table}" ({", ".join(chr(34) + n + chr(34) for n in names)}) '
            f'VALUES ({", ".join("?" for _ in names)})',
            [row[n] for n in names],
        )


def populate(
    conn: sqlite3.Connection, seed: int = 7, users: int = 12, posts: int = 60
) -> Dict[str, int]:
    """Fill the tables; returns the rows written per table. The emotions are the 28 the reference ships."""
    rnd = random.Random(seed)
    _insert(conn, "emotions", [{"id": i, "emotion": e, "icon": ic} for i, e, ic in EMOTIONS])
    rounds = [{"id": i + 1, "day": i // 4, "hour": i % 4} for i in range(12)]
    _insert(conn, "rounds", rounds)
    topics = ["politics", "sport", "music", "science", "food", "travel"]
    _insert(conn, "interests", [{"iid": i + 1, "interest": t} for i, t in enumerate(topics)])
    _insert(conn, "hashtags", [{"id": i + 1, "hashtag": f"#tag{i}"} for i in range(5)])
    _insert(
        conn,
        "user_mgmt",
        [
            {
                "id": i + 1,
                "username": f"user{i + 1}",
                "email": f"user{i + 1}@example.org",
                "password": "x",
                "leaning": rnd.choice(["left", "center", "right"]),
                "age": 20 + i,
                "user_type": "user",
                "joined_on": 1 + i % 3,
                "left_on": None if i % 5 else -1,
                "is_page": 1 if i == users - 1 else 0,
                "round_actions": 3,
                "daily_activity_level": 1,
                "cover_image": "",
            }
            for i in range(users)
        ],
    )
    _insert(
        conn,
        "websites",
        [
            {
                "id": 1,
                "name": "News",
                "rss": "http://x/rss",
                "leaning": "center",
                "category": "general",
                "language": "en",
                "country": "it",
                "last_fetched": 2,
            }
        ],
    )
    _insert(
        conn,
        "articles",
        [
            {
                "id": i + 1,
                "title": f"Article {i}",
                "summary": "s",
                "link": f"http://x/{i}",
                "website_id": 1,
                "fetched_on": 2,
            }
            for i in range(4)
        ],
    )
    _insert(
        conn,
        "images",
        [{"id": 1, "url": "http://x/i.png", "article_id": 1, "remote_article_id": 77}],
    )
    _insert(conn, "image_posts", [{"id": 1, "url": "http://x/p.png"}])
    _insert(
        conn,
        "article_topics",
        [{"id": i + 1, "article_id": i % 4 + 1, "topic_id": i % 6 + 1} for i in range(6)],
    )

    post_rows: List[Dict] = []
    for n in range(1, posts + 1):
        kind = n % 6
        parent = -1
        shared = -1
        thread = n
        if kind in (2, 3, 4) and n > 6:
            parent = rnd.randint(1, n - 1)
            thread = next((p["thread_id"] for p in post_rows if p["id"] == parent), parent)
        elif kind == 5 and n > 6:
            shared = rnd.randint(1, n - 1)
        post_rows.append(
            {
                "id": n,
                "tweet": f"post {n} #tag{n % 5}",
                "round": rounds[(n * 7) % len(rounds)]["id"],
                "user_id": rnd.randint(1, users),
                "comment_to": parent,
                "thread_id": thread,
                "shared_from": shared,
                "news_id": (n % 4) + 1 if kind == 1 else None,
                "image_id": 1 if n == 3 else None,
                "image_post_id": 1 if n == 9 else None,
                "reaction_count": 0,
                "moderated": 0,
                "is_moderation_comment": 0,
                "dedupe_key": f"k{n}" if parent != -1 else None,
                "client_action_id": f"a{n}" if n % 10 == 0 else None,
            }
        )
    _insert(conn, "post", post_rows)
    _insert(
        conn,
        "post_hashtags",
        [{"id": p["id"], "post_id": p["id"], "hashtag_id": p["id"] % 5 + 1} for p in post_rows],
    )
    _insert(
        conn,
        "post_emotions",
        [
            {"id": i + 1, "post_id": p["id"], "emotion_id": p["id"] % 28 + 1}
            for i, p in enumerate(post_rows[::2])
        ],
    )
    _insert(
        conn,
        "post_topics",
        [{"id": p["id"], "post_id": p["id"], "topic_id": p["id"] % 6 + 1} for p in post_rows],
    )
    _insert(
        conn,
        "reactions",
        [
            {
                "id": i + 1,
                "round": rounds[i % 12]["id"],
                "user_id": rnd.randint(1, users),
                "post_id": rnd.randint(1, posts),
                "type": rnd.choice(["like", "dislike"]),
            }
            for i in range(80)
        ]
        + [  # one user changes their mind on one post: the last reaction counts (latest id)
            {
                "id": 81 + i,
                "round": rounds[i % 12]["id"],
                "user_id": 1,
                "post_id": 5,
                "type": ["like", "dislike"][i % 2],
            }
            for i in range(6)
        ],
    )
    _insert(
        conn,
        "follow",
        [
            {
                "id": i + 1,
                "user_id": i % users + 1,
                "follower_id": (i * 5 + 1) % users + 1,
                "round": rounds[i % 12]["id"],
                "action": "unfollow" if 12 <= i < 24 else "follow",
            }
            for i in range(30)
        ],
    )
    _insert(
        conn,
        "mentions",
        [
            {
                "id": i + 1,
                "user_id": i % users + 1,
                "post_id": i + 1,
                "round": rounds[i % 12]["id"],
                "answered": 0,
            }
            for i in range(10)
        ],
    )
    _insert(
        conn,
        "user_interest",
        [
            {"id": i + 1, "user_id": i % users + 1, "interest_id": i % 6 + 1, "round_id": 1}
            for i in range(20)
        ],
    )
    _insert(
        conn,
        "post_sentiment",
        [
            {
                "id": p["id"],
                "post_id": p["id"],
                "user_id": p["user_id"],
                "round": p["round"],
                "topic_id": p["id"] % 6 + 1,
                "is_post": 1,
                "is_comment": 0,
                "is_reaction": 0,
                "neg": 0.1,
                "neu": 0.8,
                "pos": 0.1,
                "compound": 0.0,
            }
            for p in post_rows
        ],
    )
    _insert(
        conn,
        "post_toxicity",
        [
            {"id": p["id"], "post_id": p["id"], "toxicity": 0.01 * (p["id"] % 7)}
            for p in post_rows[:20]
        ],
    )
    _insert(
        conn,
        "voting",
        [
            {
                "vid": i + 1,
                "user_id": i % users + 1,
                "preference": "up",
                "content_type": "post",
                "content_id": i + 1,
                "round": 2,
            }
            for i in range(8)
        ],
    )
    _insert(
        conn,
        "recommendations",
        [
            {
                "id": i + 1,
                "user_id": i % users + 1,
                "post_ids": "|".join(str(rnd.randint(1, posts)) for _ in range(5)),
                "round": rounds[i % 12]["id"],
            }
            for i in range(10)
        ],
    )
    _insert(
        conn,
        "agent_opinion",
        [
            {
                "id": i + 1,
                "agent_id": i % users + 1,
                "tid": rounds[i % 12]["id"],
                "topic_id": i % 6 + 1,
                "opinion": 0.1 * (i % 10),
                "id_interacted_with": -1 if i % 3 else 2,
                "id_post": -1 if i % 2 else i + 1,
                "stubborn": 0,
            }
            for i in range(24)
        ],
    )
    _insert(
        conn,
        "stress_reward",
        [
            {
                "id": str(uuid.UUID(int=i + 1)),
                "uid": i % users + 1,
                "tid": rounds[i % 12]["id"],
                "variable": "stress",
                "type": "aggregate",
                "value": 0.2,
                "action": None,
            }
            for i in range(6)
        ],
    )
    _insert(
        conn,
        "sys_messages",
        [{"id": 1, "type": "ban", "to_uid": 2, "message": "m", "from_round": 3, "duration": 2}],
    )
    _insert(
        conn,
        "reported",
        [{"id": 1, "type": "post", "to_uid": 2, "to_post": 5, "from_uid": 3, "tid": 4}],
    )
    _insert(
        conn,
        "agent_custom_features",
        [{"id": 1, "user_id": 1, "feature_type": "custom", "key": "k", "value": "v"}],
    )
    _insert(
        conn,
        "simulation_client",
        [
            {
                "id": 1,
                "client_id": "c",
                "status": "active",
                "last_heartbeat": 1.0,
                "created_at": 1.0,
                "updated_at": 1.0,
                "submitted_round_id": 3,
            }
        ],
    )
    _insert(
        conn,
        "memory_interaction_events",
        [
            {
                "id": i + 1,
                "run_id": "run",
                "round_id": i + 1,
                "actor_user_id": i % users + 1,
                "target_user_id": 2,
                "thread_root_id": 1,
                "target_post_id": 3,
                "actor_post_id": None,
                "event_type": "reply",
                "event_text": "e",
            }
            for i in range(5)
        ],
    )
    _insert(
        conn,
        "memory_items",
        [
            {
                "id": 1,
                "run_id": "run",
                "agent_user_id": 1,
                "item_type": "episodic",
                "text": "t",
                "source_event_id": 2,
                "thread_root_id": 1,
                "other_user_id": 2,
                "round_id": 3,
                "recency_anchor_round": 3,
                "created_at": "2026-01-01 00:00:00.000000",
            }
        ],
    )
    _insert(
        conn,
        "memory_social_cards",
        [
            {
                "id": 1,
                "run_id": "run",
                "agent_user_id": 1,
                "other_user_id": 2,
                "last_round_id": 3,
                "last_thread_root_id": 1,
            }
        ],
    )
    _insert(
        conn,
        "memory_thread_cards",
        [
            {
                "id": 1,
                "run_id": "run",
                "agent_user_id": 1,
                "thread_root_id": 1,
                "last_seen_round_id": 3,
            }
        ],
    )
    _insert(
        conn,
        "memory_community_digests",
        [{"id": 1, "run_id": "run", "round_id": 3, "digest_text": "d"}],
    )
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "federation_membership" in tables:
        _insert(
            conn,
            "federation_membership",
            [
                {
                    "user_id": 1,
                    "global_agent_id": "g1",
                    "state": "active",
                    "since_tick": 0,
                    "reason": "initial",
                }
            ],
        )
        _insert(
            conn,
            "federation_ref",
            [
                {"local_kind": "post", "local_id": 4, "source_ref": "s", "fed_msg_id": "f1"},
                {"local_kind": "user", "local_id": 1, "source_ref": "s", "fed_msg_id": "f2"},
            ],
        )
        _insert(conn, "federation_export", [{"post_id": 5, "seq": 1, "tick": 1}])
        _insert(
            conn,
            "federation_exposure_log",
            [
                {
                    "tick": 1,
                    "seq": 1,
                    "viewer_uid": 2,
                    "kind": "post",
                    "source_ref": "s",
                    "exact": 1,
                    "tie": "none",
                }
            ],
        )
    conn.commit()
    return {
        r[0]: conn.execute(f'SELECT COUNT(*) FROM "{r[0]}"').fetchone()[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")
    }
