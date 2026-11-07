"""Deterministic synthetic forum datasets for the differential tests of the recommenders (F4).

``generate(n_users, seed)`` builds the rows of a forum in the form of the reference database (integer ids that grow with
creation time, as the autoincrement of YServerReddit does) and ``write_reference_db`` writes them into a copy of the
reference's clean SQLite database. The same file is then served by the reference (``tools/ref_oracle_worker.py``) and
converted to a YForum database (``YForum/utils/legacy_convert.py``) so that both stacks read exactly the same data.

What the data contains, because the recommenders react to it:

* deep threads: a comment answers a recent post of its thread with probability 0.6 (else the root), so depth grows;
* many ties: reaction counts, comment counts and topic matches are small integers, so most orderings are decided by the
  tie-break rule of the reference (``tests/parity/recsys-tiebreak.md``);
* votes: likes and dislikes, a few repeated by the same user; ``post.reaction_count`` is the number of reactions;
* follows: the reference's storage (``follow.user_id`` follows ``follow.follower_id``, ``action`` follow/unfollow, each
  pair a short alternating history, so the parity rule of ``get_follows`` matters);
* pages: accounts with ``is_page = 1``, a leaning, and posts that carry a ``news_id`` (articles mode);
* users without interests, without posts, without followers; duplicated ``user_interest`` rows; mentions, some answered;
* hashtags on posts (``/search``).

The generator uses only ``random.Random(seed)``: the same arguments give the same rows on every machine. Nothing is
written to the repository: databases are built in a temporary folder at test time.
"""

import random
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

LEANINGS = ("left", "right", "center", "neutral")
LEVELS = ("low", "mid", "high")
LANGUAGES = ("en", "it")
EDUCATION = ("hs", "bachelor", "master", "phd")
GENDERS = ("male", "female", "other")
TOXICITY = ("none", "low", "high")

TABLES = (
    "rounds",
    "user_mgmt",
    "interests",
    "user_interest",
    "websites",
    "articles",
    "post",
    "post_topics",
    "hashtags",
    "post_hashtags",
    "reactions",
    "follow",
    "mentions",
)


@dataclass
class Dataset:
    """The rows of every table (reference columns, integer ids) and a few facts used to pick users and parameters."""

    n_users: int
    seed: int
    n_rounds: int
    tables: Dict[str, List[dict]] = field(default_factory=dict)

    def rows(self, table: str) -> List[dict]:
        return self.tables[table]

    @property
    def user_ids(self) -> List[int]:
        return [row["id"] for row in self.tables["user_mgmt"]]

    def summary(self) -> Dict[str, int]:
        return {name: len(rows) for name, rows in self.tables.items()}


def _rounds(n_rounds: int) -> List[dict]:
    return [{"id": i, "day": (i - 1) // 24, "hour": (i - 1) % 24} for i in range(1, n_rounds + 1)]


def _users(rnd: random.Random, n_users: int, n_pages: int) -> List[dict]:
    users = []
    for uid in range(1, n_users + 1):
        page = uid > n_users - n_pages
        users.append(
            {
                "id": uid,
                "username": f"{'page' if page else 'user'}{uid}",
                "email": f"u{uid}@example.org",
                "password": "x",
                "user_type": "user",
                "leaning": rnd.choice(LEANINGS),
                "age": rnd.randint(18, 80),
                "oe": rnd.choice(LEVELS),
                "co": rnd.choice(LEVELS),
                "ex": rnd.choice(LEVELS),
                "ag": rnd.choice(LEVELS),
                "ne": rnd.choice(LEVELS),
                "recsys_type": "default",
                "language": rnd.choice(LANGUAGES),
                "owner": "admin",
                "education_level": rnd.choice(EDUCATION),
                "joined_on": 1,
                "frecsys_type": "default",
                "round_actions": 3,
                "gender": rnd.choice(GENDERS),
                "nationality": "it",
                "toxicity": rnd.choice(TOXICITY),
                "is_page": 1 if page else 0,
                "left_on": None,
                "daily_activity_level": 1,
                "profession": "",
            }
        )
    return users


def generate(
    n_users: int,
    seed: int = 7,
    n_rounds: Optional[int] = None,
    posts_per_user: float = 3.0,
    comments_per_user: float = 6.0,
    reactions_per_user: float = 14.0,
    follows_per_user: float = 12.0,
    n_interests: int = 12,
) -> Dataset:
    """Rows of a forum with ``n_users`` accounts (the last 2 % are news pages), deterministic in ``seed``."""
    rnd = random.Random(seed)
    n_rounds = n_rounds or max(24, min(240, n_users // 4 + 24))
    n_pages = max(2, n_users // 50)
    users = _users(rnd, n_users, n_pages)
    people = [u["id"] for u in users if not u["is_page"]]
    pages = [u["id"] for u in users if u["is_page"]]
    leaning = {u["id"]: u["leaning"] for u in users}

    interests = [{"iid": i, "interest": f"topic{i}"} for i in range(1, n_interests + 1)]
    user_interest = []
    silent = set(rnd.sample(people, max(1, len(people) // 10)))  # users without interests
    for uid in people:
        if uid in silent:
            continue
        for iid in rnd.sample(range(1, n_interests + 1), rnd.randint(1, 4)):
            user_interest.append(
                {"id": len(user_interest) + 1, "user_id": uid, "interest_id": iid, "round_id": 1}
            )
            if rnd.random() < 0.15:  # the same interest recorded twice
                user_interest.append(
                    {
                        "id": len(user_interest) + 1,
                        "user_id": uid,
                        "interest_id": iid,
                        "round_id": 2,
                    }
                )

    websites = [
        {
            "id": i + 1,
            "name": f"site{i + 1}",
            "rss": f"https://example.org/{i + 1}.xml",
            "leaning": LEANINGS[i % len(LEANINGS)],
            "category": "news",
            "last_fetched": 1,
            "country": "it",
            "language": "en",
        }
        for i in range(len(LEANINGS))
    ]

    mute = set(rnd.sample(people, max(1, len(people) // 10)))  # users that never write
    writers = [u for u in people if u not in mute]
    posts: List[dict] = []
    post_topics: List[dict] = []
    articles: List[dict] = []
    hashtags: List[dict] = []
    post_hashtags: List[dict] = []
    reactions: List[dict] = []
    mentions: List[dict] = []
    thread_members: Dict[int, List[int]] = {}
    top_level: List[int] = []
    tag_names = [f"tag{i}" for i in range(1, 15)]
    tag_id: Dict[str, int] = (
        {}
    )  # a hashtag is created when a post first uses it (ids follow first use)
    heavy = writers[
        len(writers) // 3
    ]  # a user with more than 10 distinct hashtags (``/search`` keeps 10)

    def tag(name: str) -> int:
        if name not in tag_id:
            tag_id[name] = len(tag_id) + 1
            hashtags.append({"id": tag_id[name], "hashtag": name})
        return tag_id[name]

    per_round_posts = n_users * posts_per_user / n_rounds
    per_round_comments = n_users * comments_per_user / n_rounds
    per_round_reactions = n_users * reactions_per_user / n_rounds
    page_post_rate = max(1.0, n_pages * 0.8)

    def poisson_like(mean: float) -> int:
        whole = int(mean)
        return whole + (1 if rnd.random() < mean - whole else 0)

    def add_post(user: int, rnd_id: int, comment_to: int = -1, news: Optional[int] = None) -> int:
        pid = len(posts) + 1
        thread = pid if comment_to == -1 else posts[comment_to - 1]["thread_id"]
        posts.append(
            {
                "id": pid,
                "tweet": f"post {pid} by {user}",
                "post_img": None,
                "user_id": user,
                "comment_to": comment_to,
                "thread_id": thread,
                "round": rnd_id,
                "news_id": news,
                "shared_from": -1,
                "image_id": None,
                "reaction_count": 0,
                "image_post_id": None,
                "dedupe_key": None,
                "client_action_id": None,
            }
        )
        thread_members.setdefault(thread, []).append(pid)
        if comment_to == -1:
            top_level.append(pid)
            for iid in rnd.sample(range(1, n_interests + 1), rnd.choice((0, 1, 1, 2))):
                post_topics.append({"id": len(post_topics) + 1, "post_id": pid, "topic_id": iid})
            if user == heavy:
                chosen = rnd.sample(tag_names, 5)
            elif rnd.random() < 0.25:
                chosen = rnd.sample(tag_names, rnd.randint(1, 2))
            else:
                chosen = []
            for name in chosen:
                post_hashtags.append(
                    {"id": len(post_hashtags) + 1, "post_id": pid, "hashtag_id": tag(name)}
                )
        if rnd.random() < 0.04:
            target = rnd.choice(people)
            mentions.append(
                {
                    "id": len(mentions) + 1,
                    "user_id": target,
                    "post_id": pid,
                    "round": rnd_id,
                    "answered": 1 if rnd.random() < 0.15 else 0,
                }
            )
        return pid

    for r in range(1, n_rounds + 1):
        for _ in range(poisson_like(per_round_posts)):
            add_post(rnd.choice(writers), r)
        if r % 3 == 0:
            add_post(heavy, r)
        if pages:
            for _ in range(poisson_like(page_post_rate / 4)):
                page = rnd.choice(pages)
                aid = len(articles) + 1
                site = 1 + LEANINGS.index(leaning[page])
                articles.append(
                    {
                        "id": aid,
                        "title": f"article {aid}",
                        "summary": "s",
                        "website_id": site,
                        "fetched_on": r,
                        "link": f"https://example.org/a/{aid}",
                    }
                )
                add_post(page, r, news=aid)
        for _ in range(poisson_like(per_round_comments)):
            if not top_level:
                break
            root = rnd.choice(top_level[-60:] if rnd.random() < 0.7 else top_level)
            members = thread_members[root]
            parent = rnd.choice(members[-3:]) if rnd.random() < 0.6 else root
            add_post(rnd.choice(writers), r, comment_to=parent)
        if posts:
            for _ in range(poisson_like(per_round_reactions)):
                target = posts[rnd.randrange(max(1, len(posts) - 400), len(posts))]
                user = rnd.choice(people)
                kind = "like" if rnd.random() < 0.8 else "dislike"
                for _ in range(2 if rnd.random() < 0.05 else 1):
                    reactions.append(
                        {
                            "id": len(reactions) + 1,
                            "post_id": target["id"],
                            "user_id": user,
                            "type": kind,
                            "round": r,
                        }
                    )
                    target["reaction_count"] += 1

    # follows: a pair gets an alternating history follow, unfollow, follow, ... (1 to 4 rows)
    follows: List[dict] = []
    pairs = set()
    lonely = set(rnd.sample(people, max(1, len(people) // 12)))  # nobody follows them
    for uid in people:
        for _ in range(poisson_like(follows_per_user)):
            other = rnd.choice(people + pages[:2])
            if other == uid or other in lonely or (uid, other) in pairs:
                continue
            pairs.add((uid, other))
            round_id = rnd.randint(1, n_rounds)
            for step in range(rnd.choice((1, 1, 1, 2, 3, 4))):
                follows.append(
                    {
                        "id": len(follows) + 1,
                        "user_id": uid,
                        "follower_id": other,
                        "round": min(n_rounds, round_id + step),
                        "action": "follow" if step % 2 == 0 else "unfollow",
                    }
                )

    return Dataset(
        n_users=n_users,
        seed=seed,
        n_rounds=n_rounds,
        tables={
            "rounds": _rounds(n_rounds),
            "user_mgmt": users,
            "interests": interests,
            "user_interest": user_interest,
            "websites": websites,
            "articles": articles,
            "post": posts,
            "post_topics": post_topics,
            "hashtags": hashtags,
            "post_hashtags": post_hashtags,
            "reactions": reactions,
            "follow": follows,
            "mentions": mentions,
        },
    )


def golden_dataset(group: str = "s20_content") -> Dataset:
    """The reduced real dataset: the database a real run of the reference left (``tests/golden/<group>/db_snapshot.json``).

    It holds what the reference's own routes wrote (nine users, 26 posts with comments, votes, follows, hashtags, mentions,
    interests). The snapshot has fewer ``rounds`` rows than the posts use (the traces send round numbers freely), so the
    missing rounds are added: the data stays the reference's, only the clock table is completed.
    """
    import json

    snapshot = json.loads(
        (Path(__file__).resolve().parents[1] / "golden" / group / "db_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    tables = {name: [dict(r) for r in snapshot.get(name, [])] for name in TABLES}
    last = max([1] + [p["round"] for p in tables["post"]] + [r["id"] for r in tables["rounds"]])
    have = {r["id"] for r in tables["rounds"]}
    first = min([1] + [p["round"] for p in tables["post"]])
    for number in range(first, last + 1):
        if number not in have:
            tables["rounds"].append({"id": number, "day": number, "hour": 1})
    tables["rounds"].sort(key=lambda r: r["id"])
    return Dataset(n_users=len(tables["user_mgmt"]), seed=0, n_rounds=last, tables=tables)


def write_reference_db(dataset: Dataset, reference_root: Path, path: Path) -> Path:
    """A copy of the clean database of the reference holding ``dataset`` (the Admin row of the clean file is removed)."""
    shutil.copyfile(Path(reference_root) / "data_schema" / "database_clean_server.db", path)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("DELETE FROM user_mgmt")
        for table in TABLES:
            rows = dataset.rows(table)
            if not rows:
                continue
            known = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
            columns = [
                c for c in rows[0] if c in known
            ]  # a column the clean file lacks is left out
            sql = f'INSERT INTO "{table}" ({", ".join(columns)}) VALUES ({", ".join("?" * len(columns))})'
            conn.executemany(sql, [tuple(row[c] for c in columns) for row in rows])
        conn.commit()
    finally:
        conn.close()
    return path


def sample_users(dataset: Dataset, count: int, seed: int = 11) -> List[int]:
    """The users a differential run asks: all of them when ``count`` covers the dataset, else a fixed-seed sample.

    The edge users are always included: one without followers, one without posts, one without interests, a news page,
    and the first and the last account.
    """
    ids = dataset.user_ids
    if count >= len(ids):
        return list(ids)
    rnd = random.Random(seed)
    chosen = set(rnd.sample(ids, count))
    followed = {row["follower_id"] for row in dataset.rows("follow")}
    authors = {row["user_id"] for row in dataset.rows("post")}
    interested = {row["user_id"] for row in dataset.rows("user_interest")}
    pages = {row["id"] for row in dataset.rows("user_mgmt") if row["is_page"]}
    for pool in (
        [u for u in ids if u not in followed and u not in pages],
        [u for u in ids if u not in authors and u not in pages],
        [u for u in ids if u not in interested and u not in pages],
        sorted(pages),
    ):
        if pool:
            chosen.add(pool[0])
    chosen.update((ids[0], ids[-1]))
    return sorted(chosen)
