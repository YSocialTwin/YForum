#!/usr/bin/env python3
"""Do the annotation tables of a small YForum run obey the constraints of the reference's? (F7, gate G7)

    python scripts/annotation_pilot_check.py --yforum-db RUN/database_server.db --reference-db REF/server.db [--json OUT]

The same SQL checks run on a YForum database and on a database written by the reference server (``tools/run_baseline.py``,
which switches the sentiment annotation on): one topic per post, the topics of a comment are those of its thread root,
one sentiment row per text and topic with the right flags and valid scores, hashtags unique without case, no short tag on a
post, mentions of existing users only, emotion labels from the taxonomy, no toxicity row without the model, no orphan rows.
A check passes when its violations are 0 in BOTH databases; the row counts are printed for the reader (the two runs are not
the same run: their sizes differ, their constraints must not). Exit 0: every check passes on both.
"""

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

EMOTIONS = {
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion", "curiosity", "desire",
    "disappointment", "disapproval", "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief", "joy",
    "love", "nervousness", "optimism", "pride", "realization", "relief", "remorse", "sadness", "surprise", "trust",
}  # fmt: skip
ROOT = "-1"


def q(con, sql, *params):
    return con.execute(sql, params).fetchall()


def posts(con):
    return {
        str(r[0]): {"parent": str(r[1]), "thread": str(r[2]) if r[2] is not None else None}
        for r in q(con, "select id, comment_to, thread_id from post")
    }


def topics_of(con):
    topics = defaultdict(list)
    for post, topic in q(con, "select post_id, topic_id from post_topics"):
        topics[str(post)].append(str(topic))
    return topics


def check_topic_per_root(con):
    p, t = posts(con), topics_of(con)
    return sum(1 for pid, info in p.items() if info["parent"] == ROOT and len(t.get(pid, [])) > 1)


def check_comment_topics_equal_root(con):
    p, t = posts(con), topics_of(con)
    bad = 0
    for pid, info in p.items():
        if info["parent"] != ROOT and info["thread"] in p:
            if sorted(t.get(pid, [])) != sorted(t.get(info["thread"], [])):
                bad += 1
    return bad


def check_sentiment_row_per_topic(con):
    p, t = posts(con), topics_of(con)
    rows = defaultdict(int)
    for (post,) in q(con, "select post_id from post_sentiment where coalesce(is_reaction,0) = 0"):
        rows[str(post)] += 1
    return sum(1 for pid in p if rows.get(pid, 0) != len(t.get(pid, [])))


def check_sentiment_flags(con):
    p = posts(con)
    bad = 0
    for post, a, b, c in q(
        con, "select post_id, is_post, is_comment, is_reaction from post_sentiment"
    ):
        a, b, c = (int(x or 0) for x in (a, b, c))
        info = p.get(str(post))
        if a + b + c != 1 or info is None:
            bad += 1
        elif c == 0 and ((a == 1) != (info["parent"] == ROOT)):
            bad += 1
    return bad


def check_sentiment_scores(con):
    bad = 0
    for pos, neg, neu, compound in q(con, "select pos, neg, neu, compound from post_sentiment"):
        if (
            None in (pos, neg, neu, compound)
            or not -1.0 <= compound <= 1.0
            or abs(pos + neg + neu - 1.0) > 0.01
        ):
            bad += 1
    return bad


def check_sentiment_parent(con):
    p = posts(con)
    has_text_sentiment = {
        str(r[0])
        for r in q(con, "select post_id from post_sentiment where coalesce(is_reaction,0) = 0")
    }
    bad = 0
    for post, parent in q(
        con, "select post_id, sentiment_parent from post_sentiment where coalesce(is_comment,0) = 1"
    ):
        if parent not in (None, "", "pos", "neg", "neu"):
            bad += 1
        elif parent in (None, "") and p.get(str(post), {}).get("parent") in has_text_sentiment:
            bad += 1
    return bad


def check_hashtags_unique(con):
    tags = [r[0] for r in q(con, "select hashtag from hashtags")]
    keys = [t.casefold() for t in tags]
    return (len(keys) - len(set(keys))) + sum(1 for t in tags if not t or "#" in t or " " in t)


def check_post_hashtag_length(con):
    return len(
        q(
            con,
            "select 1 from post_hashtags x join post p on p.id = x.post_id join hashtags h on h.id = x.hashtag_id "
            "where cast(p.comment_to as text) = '-1' and length(h.hashtag) < 3",
        )
    )


def check_mentions(con):
    users = {str(r[0]) for r in q(con, "select id from user_mgmt")}
    authors = {str(r[0]): str(r[1]) for r in q(con, "select id, user_id from post")}
    bad = 0
    for user, post in q(con, "select user_id, post_id from mentions"):
        if str(user) not in users or str(post) not in authors:
            bad += 1
        elif authors[str(post)] == str(user) and posts_is_root(con, post):
            bad += 1
    return bad


def posts_is_root(con, post):
    row = q(con, "select comment_to from post where id = ?", post)
    return bool(row) and str(row[0][0]) == ROOT


def check_emotions(con):
    labels = {str(r[0]) for r in q(con, "select emotion from emotions")}
    used = q(
        con, "select e.emotion from post_emotions x left join emotions e on e.id = x.emotion_id"
    )
    return (0 if len(labels) == 28 and labels == EMOTIONS else 1) + sum(
        1 for (e,) in used if e not in EMOTIONS
    )


def check_no_toxicity_without_model(con):
    return q(con, "select count(*) from post_toxicity")[0][0]


def check_no_orphans(con):
    ids = {str(r[0]) for r in q(con, "select id from post")}
    bad = 0
    for table in ("post_topics", "post_sentiment", "post_emotions", "post_hashtags", "mentions"):
        bad += sum(1 for (post,) in q(con, f"select post_id from {table}") if str(post) not in ids)
    return bad


CHECKS = [
    ("topic_per_root_post", "a post has at most one topic", check_topic_per_root),
    (
        "comment_topics_equal_root",
        "a comment has the topics of its thread root",
        check_comment_topics_equal_root,
    ),
    (
        "sentiment_row_per_topic",
        "one text-sentiment row per post and topic",
        check_sentiment_row_per_topic,
    ),
    (
        "sentiment_flags",
        "is_post / is_comment / is_reaction: exactly one, consistent with the post",
        check_sentiment_flags,
    ),
    ("sentiment_scores", "compound in [-1, 1], pos + neg + neu = 1", check_sentiment_scores),
    (
        "sentiment_parent",
        "sentiment_parent of a comment: '', pos, neg or neu, set when the parent has sentiment",
        check_sentiment_parent,
    ),
    (
        "hashtags_unique",
        "hashtags unique without case, no '#', no space, not empty",
        check_hashtags_unique,
    ),
    (
        "post_hashtag_length",
        "no hashtag shorter than 3 characters linked to a post",
        check_post_hashtag_length,
    ),
    ("mentions_valid", "mentions of existing users, no self-mention on a post", check_mentions),
    ("emotions_valid", "28 labels of the taxonomy; post_emotions only with those", check_emotions),
    (
        "no_toxicity_without_model",
        "no post_toxicity row when the model is not there",
        check_no_toxicity_without_model,
    ),
    ("no_orphans", "annotation rows point at existing posts", check_no_orphans),
]
COUNT_TABLES = (
    "post",
    "post_topics",
    "post_sentiment",
    "post_emotions",
    "hashtags",
    "post_hashtags",
    "mentions",
    "post_toxicity",
)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--yforum-db", required=True)
    ap.add_argument("--reference-db", required=True)
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    for path in (args.yforum_db, args.reference_db):
        if not Path(path).exists():
            print(f"NOT EXECUTED: {path} does not exist", file=sys.stderr)
            return 3
    cons = {
        "reference": sqlite3.connect(args.reference_db),
        "yforum": sqlite3.connect(args.yforum_db),
    }
    rows, failed = [], 0
    for name, title, fn in CHECKS:
        result = {side: fn(con) for side, con in cons.items()}
        ok = all(v == 0 for v in result.values())
        failed += 0 if ok else 1
        rows.append(
            {"check": name, "title": title, **result, "status": "SAME" if ok else "DIFFERENT"}
        )
    counts = {
        side: {t: q(con, f"select count(*) from {t}")[0][0] for t in COUNT_TABLES}
        for side, con in cons.items()
    }
    lines = [f"annotation_pilot_check: {len(CHECKS)} constraints on both databases"]
    for r in rows:
        lines.append(
            f"  [{r['status']:9}] {r['check']:28} reference violations {r['reference']:3}  yforum violations {r['yforum']:3}   {r['title']}"
        )
    lines.append(
        "  rows:  "
        + "  ".join(
            f"{t}: ref {counts['reference'][t]} / yf {counts['yforum'][t]}" for t in COUNT_TABLES
        )
    )
    lines.append(
        f"result: {'every constraint holds in both' if not failed else str(failed) + ' constraint(s) violated'}"
    )
    print("\n".join(lines))
    if args.json:
        Path(args.json).write_text(
            json.dumps({"rows": rows, "counts": counts, "failed": failed}, indent=1),
            encoding="utf-8",
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
