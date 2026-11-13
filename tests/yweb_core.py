"""The queries YWeb runs on the forum tables, re-implemented in SQLAlchemy Core (F2).

YWeb is not imported. ``TABLES`` declares the tables with the column types YWeb's ORM declares (integer ids, a
``created_at`` it adds itself); each ``Query`` is one query or one small piece of YWeb's Python around a query,
written from the source named in ``source`` (``file:function``). ``run_queries`` executes them on a connection and
``compare`` runs them on a reference-schema database and on a YForum database that hold the same data, mapping the
YForum ids back with the legacy-id decoding, and classifies each query:

    same       identical result (sequences included)
    order      the same rows, in a different order (ties that were broken by the autoincrement id)
    different  a different result, no error: the query silently means something else
    error      the query raises (an exception of the driver or of the Python around it)

The verdicts are what ``tests/parity/yweb_compat.md`` reports and ``tests/test_yweb_compat.py`` asserts.
"""

import datetime as _dt
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    case,
    desc,
    func,
    insert,
    or_,
    select,
)

from YForum.legacy_ids import decode_legacy_id

metadata = MetaData()


def _t(name, *columns):
    return Table(name, metadata, *columns)


I = Integer
user_mgmt = _t(
    "user_mgmt",
    Column("id", I, primary_key=True),
    Column("username", String(15)),
    Column("email", String(50)),
    Column("password", String(80)),
    Column("user_type", String(10)),
    Column("joined_on", I),
    Column("left_on", I),
    Column("is_page", I),
    Column("round_actions", I),
    Column("toxicity", String(10)),
    Column("cover_image", String(400)),
)
post = _t(
    "post",
    Column("id", I, primary_key=True),
    Column("tweet", Text),
    Column("round", I),
    Column("user_id", I),
    Column("comment_to", I),
    Column("thread_id", I),
    Column("news_id", String(50)),
    Column("image_id", I),
    Column("image_post_id", I),
    Column("dedupe_key", String(64)),
    Column("client_action_id", String(96)),
    Column("created_at", DateTime),
    Column("shared_from", I),
    Column("reaction_count", I),
    Column("moderated", I),
    Column("is_moderation_comment", I),
)
rounds = _t("rounds", Column("id", I, primary_key=True), Column("day", I), Column("hour", I))
reactions = _t(
    "reactions",
    Column("id", I, primary_key=True),
    Column("round", I),
    Column("user_id", I),
    Column("post_id", I),
    Column("type", String(10)),
)
follow = _t(
    "follow",
    Column("id", I, primary_key=True),
    Column("user_id", I),
    Column("follower_id", I),
    Column("round", I),
    Column("action", String(10)),
)
mentions = _t(
    "mentions",
    Column("id", I, primary_key=True),
    Column("user_id", I),
    Column("post_id", I),
    Column("round", I),
    Column("answered", I),
)
reported = _t(
    "reported",
    Column("id", I, primary_key=True),
    Column("type", String(50)),
    Column("to_uid", I),
    Column("to_post", I),
    Column("from_uid", I),
    Column("tid", I),
)
hashtags = _t("hashtags", Column("id", I, primary_key=True), Column("hashtag", String(20)))
post_hashtags = _t(
    "post_hashtags",
    Column("id", I, primary_key=True),
    Column("post_id", I),
    Column("hashtag_id", I),
)
emotions = _t(
    "emotions",
    Column("id", I, primary_key=True),
    Column("emotion", String(20)),
    Column("icon", String(20)),
)
post_emotions = _t(
    "post_emotions",
    Column("id", I, primary_key=True),
    Column("post_id", I),
    Column("emotion_id", I),
)
interests = _t("interests", Column("iid", I, primary_key=True), Column("interest", String(20)))
post_topics = _t(
    "post_topics", Column("id", I, primary_key=True), Column("post_id", I), Column("topic_id", I)
)
user_interest = _t(
    "user_interest",
    Column("id", I, primary_key=True),
    Column("user_id", I),
    Column("interest_id", I),
    Column("round_id", I),
)
post_sentiment = _t(
    "post_sentiment",
    Column("id", I, primary_key=True),
    Column("post_id", I),
    Column("user_id", I),
    Column("round", I),
    Column("topic_id", I),
    Column("is_post", I),
    Column("is_comment", I),
    Column("is_reaction", I),
    Column("neg", Float),
    Column("neu", Float),
    Column("pos", Float),
    Column("compound", Float),
)
recommendations = _t(
    "recommendations",
    Column("id", I, primary_key=True),
    Column("user_id", I),
    Column("post_ids", String(500)),
    Column("round", I),
)
reply_inbox_state = _t(
    "reply_inbox_state",
    Column("user_id", I, primary_key=True),
    Column("last_seen_reply_id", I),
)
articles = _t(
    "articles",
    Column("id", I, primary_key=True),
    Column("title", String(200)),
    Column("summary", String(500)),
    Column("link", String(200)),
    Column("website_id", I),
    Column("fetched_on", I),
)

SIM_TIME = func.coalesce(rounds.c.day, -1) * 24 + func.coalesce(rounds.c.hour, -1)
LAST_ROUND_WINDOW = 120


def root_filter(column):
    """``_root_post_filter`` / ``_is_root_reference``: NULL or the -1 sentinel."""
    return or_(column.is_(None), column == -1)


@dataclass
class Query:
    key: str
    source: str
    description: str
    run: Callable[[Any, Any], Any]  # (connection, viewer id of the data) -> a result
    expect_sqlite: str = "same"
    expect_postgresql: Optional[str] = None  # default: as sqlite
    note: str = ""
    unordered: bool = False  # the result is a set: compare sorted


def _reaction_aggregates():
    return (
        select(
            reactions.c.post_id.label("post_id"),
            func.sum(case((reactions.c.type == "like", 1), else_=0)).label("like_count"),
            func.sum(case((reactions.c.type == "dislike", 1), else_=0)).label("dislike_count"),
        )
        .group_by(reactions.c.post_id)
        .subquery()
    )


def _comment_counts():
    return (
        select(post.c.thread_id.label("thread_id"), func.count(post.c.id).label("comment_count"))
        .where(and_(post.c.comment_to.isnot(None), post.c.comment_to != -1))
        .group_by(post.c.thread_id)
        .subquery()
    )


# ------------------------------------------------------------------------------------------ queries


def feed_new(conn, ctx):
    stmt = (
        select(post.c.id)
        .where(root_filter(post.c.comment_to))
        .outerjoin(rounds, post.c.round == rounds.c.id)
        .order_by(SIM_TIME.desc(), post.c.id.desc())
        .limit(20)
    )
    return [r[0] for r in conn.execute(stmt)]


def feed_new_count(conn, ctx):
    return conn.execute(
        select(func.count()).select_from(post).where(root_filter(post.c.comment_to))
    ).scalar()


def feed_top(conn, ctx):
    sub = _reaction_aggregates()
    score = func.coalesce(sub.c.like_count, 0) - func.coalesce(sub.c.dislike_count, 0)
    stmt = (
        select(post.c.id)
        .where(root_filter(post.c.comment_to))
        .outerjoin(sub, sub.c.post_id == post.c.id)
        .outerjoin(rounds, post.c.round == rounds.c.id)
        .order_by(score.desc(), SIM_TIME.desc(), post.c.id.desc())
        .limit(20)
    )
    return [r[0] for r in conn.execute(stmt)]


def feed_most_commented(conn, ctx):
    sub = _comment_counts()
    count = func.coalesce(sub.c.comment_count, 0)
    stmt = (
        select(post.c.id)
        .where(root_filter(post.c.comment_to))
        .outerjoin(sub, sub.c.thread_id == post.c.id)
        .outerjoin(rounds, post.c.round == rounds.c.id)
        .order_by(count.desc(), SIM_TIME.desc(), post.c.id.desc())
        .limit(20)
    )
    return [r[0] for r in conn.execute(stmt)]


def feed_hot(conn, ctx):
    sub = _reaction_aggregates()
    net = func.coalesce(sub.c.like_count, 0) - func.coalesce(sub.c.dislike_count, 0)
    sign = case((net > 0, 1), (net < 0, -1), else_=0)
    hot = func.log(func.abs(net) + 1) / func.log(10.0) + sign * (SIM_TIME / 12.0)
    stmt = (
        select(post.c.id)
        .where(root_filter(post.c.comment_to))
        .outerjoin(sub, sub.c.post_id == post.c.id)
        .outerjoin(rounds, post.c.round == rounds.c.id)
        .order_by(hot.desc(), SIM_TIME.desc(), post.c.id.desc())
        .limit(20)
    )
    return [r[0] for r in conn.execute(stmt)]


def comment_counts(conn, ctx):
    sub = _comment_counts()
    return sorted(conn.execute(select(sub.c.thread_id, sub.c.comment_count)).all(), key=repr)


def share_counts(conn, ctx):
    stmt = (
        select(post.c.shared_from, func.count(post.c.id))
        .where(and_(post.c.shared_from.isnot(None), post.c.shared_from != -1))
        .group_by(post.c.shared_from)
    )
    return sorted(conn.execute(stmt).all(), key=repr)


def reaction_tallies(conn, ctx):
    """``_calculate_vote_tallies`` for every post that has reactions."""
    out = []
    for (pid,) in conn.execute(select(reactions.c.post_id).distinct()).all():
        likes = conn.execute(
            select(func.count(reactions.c.id)).where(
                reactions.c.post_id == pid, reactions.c.type == "like"
            )
        ).scalar()
        dislikes = conn.execute(
            select(func.count(reactions.c.id)).where(
                reactions.c.post_id == pid, reactions.c.type == "dislike"
            )
        ).scalar()
        out.append((pid, int(likes), int(dislikes)))
    return sorted(out, key=repr)


def viewer_vote(conn, ctx):
    """``_viewer_vote_subquery``: the latest reaction of the viewer on each post, by ``max(Reactions.id)``."""
    latest = (
        select(func.max(reactions.c.id).label("latest_id"), reactions.c.post_id.label("post_id"))
        .where(reactions.c.user_id == ctx["viewer"])
        .group_by(reactions.c.post_id)
        .subquery()
    )
    stmt = select(reactions.c.post_id, reactions.c.type).join(
        latest, latest.c.latest_id == reactions.c.id
    )
    return sorted(conn.execute(stmt).all(), key=repr)


def report_maps(conn, ctx):
    """``_fetch_viewer_report_map`` and ``_fetch_report_count_map``: the Python around them casts ids with int()."""
    post_ids = [r[0] for r in conn.execute(select(post.c.id).order_by(post.c.id).limit(30))]
    normalized = [int(pid) for pid in post_ids if pid]
    counts = conn.execute(
        select(reported.c.to_post, func.count(reported.c.id))
        .where(reported.c.to_post.in_(normalized))
        .group_by(reported.c.to_post)
    ).all()
    return sorted(((int(a), int(b)) for a, b in counts if a is not None), key=repr)


def elicited_emotions(conn, ctx):
    stmt = (
        select(emotions.c.emotion, emotions.c.icon, emotions.c.id)
        .select_from(post_emotions)
        .join(emotions, post_emotions.c.emotion_id == emotions.c.id)
        .where(post_emotions.c.post_id == ctx["post"])
    )
    return sorted(set(conn.execute(stmt).all()), key=repr)


def thread_comments(conn, ctx):
    stmt = (
        select(post.c.id, post.c.user_id, post.c.comment_to, user_mgmt.c.username)
        .join(user_mgmt, post.c.user_id == user_mgmt.c.id)
        .where(post.c.thread_id == ctx["thread"])
    )
    return sorted(conn.execute(stmt).all(), key=repr)


def thread_tree(conn, ctx):
    """``fetch_thread``: posts of the thread by ``Post.id``; the first is the root; parents by ``comment_to``."""
    thread_posts = conn.execute(
        select(post.c.id, post.c.comment_to)
        .where(post.c.thread_id == ctx["thread"])
        .order_by(post.c.id.asc())
    ).all()
    children: Dict[Any, List[Any]] = {}
    for pid, comment_to in thread_posts:
        parent = comment_to if comment_to not in (-1, None) else None
        children.setdefault(pid, [])
        if parent is not None:
            children.setdefault(parent, []).append(pid)
    root = thread_posts[0][0]

    def build(node):
        return {"id": node, "children": [build(c) for c in children.get(node, [])]}

    return build(root)


def unanswered_mentions(conn, ctx):
    author = user_mgmt.alias("author")
    stmt = (
        select(mentions.c.id, author.c.username, post.c.user_id, post.c.tweet)
        .select_from(mentions)
        .join(post, post.c.id == mentions.c.post_id)
        .join(author, author.c.id == post.c.user_id)
        .where(mentions.c.user_id == ctx["viewer"], mentions.c.answered == 0)
    )
    return sorted(conn.execute(stmt).all(), key=repr)


def report_count(conn, ctx):
    return conn.execute(
        select(func.count()).select_from(reported).where(reported.c.to_post == ctx["post"])
    ).scalar()


def current_round(conn, ctx):
    return conn.execute(
        select(rounds.c.id, rounds.c.day, rounds.c.hour).order_by(
            rounds.c.day.desc(), rounds.c.hour.desc()
        )
    ).first()


def user_by_name(conn, ctx):
    return conn.execute(
        select(user_mgmt.c.id, user_mgmt.c.username).where(user_mgmt.c.username == "user3")
    ).all()


def _trending(conn, name_table, key_col, count_col, join_table, join_key, window):
    last = conn.execute(
        select(rounds.c.day, rounds.c.hour).order_by(desc(rounds.c.day), desc(rounds.c.hour))
    ).first()
    last_round = last[0] * 24 + last[1]
    stmt = (
        select(key_col, count_col.label("name"), func.count(join_key).label("count"))
        .select_from(name_table)
        .join(join_table, join_key == key_col)
        .join(post, post.c.id == join_table.c.post_id)
        .where(post.c.round >= last_round - window)
        .group_by(key_col, count_col)
        .order_by(desc("count"))
        .limit(10)
    )
    return conn.execute(stmt).all()


def trending_hashtags(conn, ctx):
    return _trending(
        conn,
        hashtags,
        hashtags.c.id,
        hashtags.c.hashtag,
        post_hashtags,
        post_hashtags.c.hashtag_id,
        LAST_ROUND_WINDOW,
    )


def trending_hashtags_narrow(conn, ctx):
    return _trending(
        conn,
        hashtags,
        hashtags.c.id,
        hashtags.c.hashtag,
        post_hashtags,
        post_hashtags.c.hashtag_id,
        40,
    )


def trending_topics_narrow(conn, ctx):
    return _trending(
        conn,
        interests,
        interests.c.iid,
        interests.c.interest,
        post_topics,
        post_topics.c.topic_id,
        40,
    )


def active_follow_pairs(conn, ctx):
    """``_active_follow_pairs``: events by round time then ``Follow.id``; the last event of a pair wins."""
    events = conn.execute(
        select(follow.c.user_id, follow.c.follower_id, follow.c.action)
        .outerjoin(rounds, follow.c.round == rounds.c.id)
        .order_by(rounds.c.day.asc(), rounds.c.hour.asc(), follow.c.id.asc())
    ).all()
    latest = {}
    for order, (user_id, follower_id, action) in enumerate(events):
        latest[(user_id, follower_id)] = (order, str(action or "").strip().lower())
    return sorted(
        ((u, f) for (u, f), (_, action) in latest.items() if action == "follow" and u != f),
        key=repr,
    )


def user_recent_posts(conn, ctx):
    stmt = (
        select(post.c.id)
        .where(post.c.user_id == ctx["viewer"], root_filter(post.c.comment_to))
        .order_by(desc(post.c.id))
        .limit(10)
    )
    return [r[0] for r in conn.execute(stmt)]


def user_liked_posts(conn, ctx):
    stmt = (
        select(post.c.id)
        .join(reactions, reactions.c.post_id == post.c.id)
        .where(reactions.c.type == "like", reactions.c.user_id == ctx["viewer"])
        .order_by(desc(post.c.id))
        .limit(10)
    )
    return [r[0] for r in conn.execute(stmt)]


def notifications(conn, ctx):
    """``rnotifications``: replies to the viewer's posts newer than ``last_seen_reply_id`` (``Reply.id > cutoff``)."""
    from sqlalchemy.orm import aliased  # noqa: F401  (Core aliases below)

    reply = post.alias("reply")
    parent = post.alias("parent")
    state = conn.execute(
        select(reply_inbox_state.c.last_seen_reply_id).where(
            reply_inbox_state.c.user_id == ctx["viewer"]
        )
    ).scalar()
    cutoff = int(state or 0)
    base = (
        parent.c.user_id == ctx["viewer"],
        reply.c.user_id != ctx["viewer"],
        and_(reply.c.comment_to.isnot(None), reply.c.comment_to != -1),
    )
    unread = conn.execute(
        select(func.count(reply.c.id))
        .select_from(reply)
        .join(parent, reply.c.comment_to == parent.c.id)
        .where(*base, reply.c.id > cutoff)
    ).scalar()
    newest = conn.execute(
        select(func.max(reply.c.id))
        .select_from(reply)
        .join(parent, reply.c.comment_to == parent.c.id)
        .where(*base)
    ).scalar()
    return {"unread": int(unread or 0), "max_reply": int(newest or 0)}


def recommendations_list(conn, ctx):
    return sorted(
        conn.execute(
            select(recommendations.c.user_id, recommendations.c.post_ids, recommendations.c.round)
        ).all(),
        key=repr,
    )


def sentiment_of_post(conn, ctx):
    return sorted(
        conn.execute(
            select(post_sentiment.c.post_id, post_sentiment.c.compound).where(
                post_sentiment.c.post_id == ctx["post"]
            )
        ).all(),
        key=repr,
    )


# ----------------------------------------------------------------------------------------- inserts


def _post_row(round_id, user_id):
    return dict(
        tweet="written through YWeb",
        round=round_id,
        user_id=user_id,
        comment_to=-1,
        thread_id=None,
        shared_from=-1,
        reaction_count=0,
        moderated=0,
        is_moderation_comment=0,
        created_at=_dt.datetime(2026, 1, 1),
    )


def insert_post(conn, ctx):
    """``create_post_reddit``: ``Post(...)`` without an id, round = ``_get_current_round()``."""
    current = conn.execute(
        select(rounds.c.id).order_by(rounds.c.day.desc(), rounds.c.hour.desc())
    ).scalar()
    conn.execute(insert(post).values(**_post_row(current, ctx["viewer"])))
    return conn.execute(select(func.count()).select_from(post)).scalar()


def insert_reaction(conn, ctx):
    """``apply_vote``: ``Reactions(...)`` without an id."""
    current = conn.execute(
        select(rounds.c.id).order_by(rounds.c.day.desc(), rounds.c.hour.desc())
    ).scalar()
    conn.execute(
        insert(reactions).values(
            round=current, user_id=ctx["viewer"], post_id=ctx["post"], type="like"
        )
    )
    return conn.execute(select(func.count()).select_from(reactions)).scalar()


def insert_mention(conn, ctx):
    current = conn.execute(
        select(rounds.c.id).order_by(rounds.c.day.desc(), rounds.c.hour.desc())
    ).scalar()
    conn.execute(
        insert(mentions).values(
            user_id=ctx["viewer"], post_id=ctx["post"], round=current, answered=0
        )
    )
    return conn.execute(select(func.count()).select_from(mentions)).scalar()


def insert_follow(conn, ctx):
    current = conn.execute(
        select(rounds.c.id).order_by(rounds.c.day.desc(), rounds.c.hour.desc())
    ).scalar()
    conn.execute(
        insert(follow).values(
            user_id=ctx["viewer"], follower_id=ctx["other"], round=current, action="follow"
        )
    )
    return conn.execute(select(func.count()).select_from(follow)).scalar()


def insert_reply_inbox_state(conn, ctx):
    """``rnotifications``: ``ReplyInboxState(user_id=..., last_seen_reply_id=0)`` and the update to the newest reply."""
    conn.execute(insert(reply_inbox_state).values(user_id=ctx["viewer"], last_seen_reply_id=0))
    return conn.execute(select(func.count()).select_from(reply_inbox_state)).scalar()


# ---------------------------------------------------------------------------------------------- runner

from YForum.YServer.classes import models as _models  # noqa: E402

_ALL_TABLES = list(_models.MODEL_TABLES)


def native_id(table: str, old_id: int) -> str:
    """An id that carries no order, as ``ids.new_id`` makes them (uuid5 of a name): the YForum id of row ``old_id``."""
    import uuid

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"yforum|native|{table}|{old_id}"))


def native_reverse(limit: int = 400) -> Dict[str, int]:
    return {native_id(t, n): n for t in _ALL_TABLES for n in range(limit)}


def normalize(value: Any, reverse: Optional[Dict[str, int]] = None) -> Any:
    """Plain Python with the YForum ids mapped back to the integers of the reference.

    ``reverse`` maps ids made by ``native_id``; without it the ids are decoded as reversible legacy ids.
    """
    if isinstance(value, dict):
        return {normalize(k, reverse): normalize(v, reverse) for k, v in value.items()}
    if isinstance(value, (list, tuple)) or hasattr(value, "_mapping"):
        return [normalize(v, reverse) for v in value]
    if isinstance(value, str):
        if value == "-1":
            return -1
        if reverse is not None:
            if value in reverse:
                return reverse[value]
            if "|" in value and all(p in reverse or p == "-1" for p in value.split("|")):
                return "|".join(str(normalize(p, reverse)) for p in value.split("|"))
            return value
        decoded = decode_legacy_id(value, _ALL_TABLES)
        if decoded is not None:
            return decoded[1]
        if "|" in value and all(
            decode_legacy_id(p, _ALL_TABLES) or p == "-1" for p in value.split("|")
        ):
            return "|".join(str(normalize(p)) for p in value.split("|"))
    return value


def run_one(engine, query: Query, ctx: Dict[str, Any], reverse=None):
    """(status, result) of one query; the transaction is always rolled back so the data stay the same."""
    conn = engine.connect()
    trans = conn.begin()
    try:
        result = normalize(query.run(conn, ctx), reverse)
        if query.unordered and isinstance(result, list):
            result = sorted(result, key=repr)
        return "ok", result
    except Exception as exc:  # the verdict "error" records what was raised
        return "error", f"{type(exc).__name__}"
    finally:
        trans.rollback()
        conn.close()


def classify(reference, yforum) -> str:
    ref_status, ref_result = reference
    yf_status, yf_result = yforum
    if ref_status == "error":
        return "reference-error"
    if yf_status == "error":
        return "error"
    if ref_result == yf_result:
        return "same"
    if isinstance(ref_result, list) and isinstance(yf_result, list):
        if sorted(map(repr, ref_result)) == sorted(map(repr, yf_result)):
            return "order"
    return "different"


def contexts(native: bool = False):
    """The ids the queries are asked about: in the reference's integers and in the YForum ids (same rows)."""
    from YForum.legacy_ids import legacy_id

    ref = {"viewer": 1, "other": 2, "post": 5, "thread": 3}
    make = native_id if native else legacy_id
    yf = {
        "viewer": make("user_mgmt", 1),
        "other": make("user_mgmt", 2),
        "post": make("post", 5),
        "thread": make("post", 3),
    }
    return ref, yf


def compare_all(
    ref_engine, yf_engine, queries: List[Query], native: bool = False
) -> Dict[str, Dict[str, Any]]:
    """Run every query on both databases; ``native``: the YForum ids were made by ``native_id``."""
    ref_ctx, yf_ctx = contexts(native)
    reverse = native_reverse() if native else None
    out = {}
    for query in queries:
        ref = run_one(ref_engine, query, ref_ctx)
        yf = run_one(yf_engine, query, yf_ctx, reverse)
        out[query.key] = {"verdict": classify(ref, yf), "reference": ref, "yforum": yf}
    return out


# ------------------------------------------------------------------------------------- databases

# What YWeb's ``ensure_experiment_schema_for_uri`` does to an experiment database, from
# ``y_web/src/experiment/schema.py`` (checked against the file in tests/test_yweb_compat.py when YWeb is available).
YWEB_ENSURE_COLUMNS = {
    "rounds": {"created_at": ("DATETIME", "TIMESTAMP")},
    "user_mgmt": {
        "cover_image": ("VARCHAR(400)", "VARCHAR(400)"),
        "last_active_day": ("INTEGER", "INTEGER"),
    },
    "post": {
        "image_post_id": ("INTEGER", "INTEGER"),
        "dedupe_key": ("VARCHAR(64)", "VARCHAR(64)"),
        "client_action_id": ("VARCHAR(96)", "VARCHAR(96)"),
        "created_at": ("DATETIME", "TIMESTAMP"),
    },
    "images": {"remote_article_id": ("INTEGER", "INTEGER")},
}
YWEB_REPLY_INBOX_DDL = {
    "sqlite": """CREATE TABLE IF NOT EXISTS reply_inbox_state (
        user_id INTEGER PRIMARY KEY REFERENCES user_mgmt(id),
        last_seen_reply_id INTEGER NOT NULL DEFAULT 0)""",
    "postgresql": """CREATE TABLE IF NOT EXISTS reply_inbox_state (
        user_id INTEGER PRIMARY KEY REFERENCES user_mgmt(id) ON DELETE CASCADE,
        last_seen_reply_id INTEGER NOT NULL DEFAULT 0)""",
}


def apply_yweb_ensure(engine) -> Optional[str]:
    """The additive part of YWeb's schema ensure on an engine; returns the error text when it fails.

    On PostgreSQL YWeb runs all its DDL in one transaction, so one failing statement undoes the rest: the function does
    the same.
    """
    from sqlalchemy import inspect, text

    dialect = engine.dialect.name
    index = 1 if dialect == "postgresql" else 0
    try:
        with engine.begin() as conn:
            conn.execute(text(YWEB_REPLY_INBOX_DDL[dialect]))
            for table, columns in YWEB_ENSURE_COLUMNS.items():
                have = {c["name"] for c in inspect(conn).get_columns(table)}
                for name, ddls in columns.items():
                    if name not in have:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddls[index]}"))
    except Exception as exc:
        return f"{type(exc).__name__}: {str(exc).splitlines()[0][:160]}"
    return None


def copy_reference_to(engine, source_path) -> None:
    """Create the reference-schema tables of an SQLite file on ``engine`` (any dialect) and copy the rows."""
    import sqlite3

    from sqlalchemy import Boolean, MetaData, create_engine, text

    src_engine = create_engine(f"sqlite:///{source_path}")
    meta = MetaData()
    meta.reflect(src_engine)
    for table in meta.tables.values():
        for column in table.columns:
            column.type = column.type.as_generic()
    meta.create_all(engine)
    with src_engine.connect() as src, engine.begin() as dst:
        for table in meta.sorted_tables:
            rows = [dict(r._mapping) for r in src.execute(table.select())]
            for row in rows:
                for column in table.columns:
                    if isinstance(column.type, Boolean) and row[column.name] is not None:
                        row[column.name] = bool(row[column.name])
                    if isinstance(column.type, DateTime) and isinstance(row[column.name], str):
                        row[column.name] = _dt.datetime.fromisoformat(row[column.name])
            if rows:
                dst.execute(table.insert(), rows)
            pk = [c.name for c in table.primary_key.columns]
            if (
                engine.dialect.name == "postgresql"
                and len(pk) == 1
                and isinstance(table.c[pk[0]].type, Integer)
            ):
                dst.execute(  # the serial counter follows the ids that were copied
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{table.name}', '{pk[0]}'), "
                        f"COALESCE((SELECT MAX({pk[0]}) FROM {table.name}), 1))"
                    )
                )
    src_engine.dispose()
    del sqlite3


def _query_list() -> List[Query]:
    f = "y_web/src/forum/service/queries.py"
    d = "y_web/src/data_access"
    return [
        Query(
            "feed_new",
            f"{f}:fetch_feed_page (new)",
            "root posts, newest simulation time first, ties by Post.id desc",
            feed_new,
        ),
        Query("feed_new_count", f"{f}:fetch_feed_page", "number of root posts", feed_new_count),
        Query("feed_top", f"{f}:fetch_feed_page (top)", "root posts by likes - dislikes", feed_top),
        Query(
            "feed_most_commented",
            f"{f}:fetch_feed_page (most_commented)",
            "root posts by comment count",
            feed_most_commented,
        ),
        Query("feed_hot", f"{f}:fetch_feed_page (hot)", "Reddit-style hot rank in SQL", feed_hot),
        Query(
            "comment_counts",
            f"{f}:_comment_count_subquery",
            "comments per thread (comment_to != -1)",
            comment_counts,
        ),
        Query(
            "share_counts",
            f"{f}:_share_count_subquery",
            "shares per post (shared_from != -1)",
            share_counts,
        ),
        Query(
            "reaction_tallies",
            "y_web/src/forum/actions/reactions.py:_calculate_vote_tallies",
            "likes and dislikes per post",
            reaction_tallies,
        ),
        Query(
            "viewer_vote",
            f"{f}:_viewer_vote_subquery",
            "latest reaction of the viewer per post via max(Reactions.id)",
            viewer_vote,
        ),
        Query(
            "report_maps",
            f"{f}:_fetch_report_count_map",
            "report counts; ids cast with int()",
            report_maps,
        ),
        Query(
            "elicited_emotions",
            f"{d}/posts.py:get_elicited_emotions",
            "emotions of a post",
            elicited_emotions,
        ),
        Query(
            "thread_comments",
            f"{d}/posts.py:_fetch_thread_comments",
            "posts of a thread with their author",
            thread_comments,
        ),
        Query(
            "thread_tree",
            f"{f}:fetch_thread",
            "thread ordered by Post.id, first row is the root",
            thread_tree,
        ),
        Query(
            "unanswered_mentions",
            f"{d}/posts.py:get_unanswered_mentions",
            "mentions of a user not yet answered",
            unanswered_mentions,
        ),
        Query("report_count", f"{d}/posts.py:get_report_count", "reports of a post", report_count),
        Query(
            "current_round",
            "y_web/src/forum/actions/posts.py:_get_current_round",
            "latest round by day and hour",
            current_round,
        ),
        Query(
            "user_by_name",
            f"{d}/posts.py:get_unanswered_mentions",
            "user by username",
            user_by_name,
        ),
        Query(
            "trending_hashtags",
            f"{d}/trends.py:get_trending_hashtags",
            "hashtags of recent posts (Post.round >= last_round - 120)",
            trending_hashtags,
        ),
        Query(
            "trending_hashtags_narrow",
            f"{d}/trends.py:get_trending_hashtags",
            "the same with a window of 40 rounds",
            trending_hashtags_narrow,
        ),
        Query(
            "trending_topics_narrow",
            f"{d}/trends.py:get_trending_topics",
            "topics of recent posts, window of 40 rounds",
            trending_topics_narrow,
        ),
        Query(
            "active_follow_pairs",
            f"{d}/users.py:_active_follow_pairs",
            "latest follow/unfollow per pair, events by round time then Follow.id",
            active_follow_pairs,
        ),
        Query(
            "user_recent_posts",
            f"{d}/posts.py:get_user_recent_posts (recent)",
            "root posts of a user, newest Post.id first",
            user_recent_posts,
        ),
        Query(
            "user_liked_posts",
            f"{d}/posts.py:get_user_recent_posts (liked)",
            "posts a user liked, newest Post.id first",
            user_liked_posts,
        ),
        Query(
            "notifications",
            "y_web/routes/social/forum.py:rnotifications",
            "unread replies: Reply.id > cutoff, max(Reply.id), int() casts",
            notifications,
        ),
        Query(
            "recommendations_list",
            f"{d}/posts.py",
            "recommendation rows (post_ids list)",
            recommendations_list,
        ),
        Query(
            "sentiment_of_post",
            "y_web/src/forum/actions/reactions.py:apply_vote",
            "sentiment record of a post",
            sentiment_of_post,
        ),
        Query(
            "insert_post",
            "y_web/src/forum/actions/posts.py:create_post_reddit",
            "INSERT of a post without an id",
            insert_post,
        ),
        Query(
            "insert_reaction",
            "y_web/src/forum/actions/reactions.py:apply_vote",
            "INSERT of a reaction without an id",
            insert_reaction,
        ),
        Query(
            "insert_mention",
            "y_web/src/forum/actions/posts.py:create_comment_reddit",
            "INSERT of a mention without an id",
            insert_mention,
        ),
        Query(
            "insert_follow",
            "y_web/routes/interactions",
            "INSERT of a follow without an id",
            insert_follow,
        ),
        Query(
            "insert_reply_inbox_state",
            "y_web/routes/social/forum.py:rnotifications",
            "INSERT of the reply inbox state of a user",
            insert_reply_inbox_state,
        ),
    ]


UNORDERED = {
    "trending_hashtags",
    "trending_hashtags_narrow",
    "trending_topics_narrow",
    "comment_counts",
    "share_counts",
    "reaction_tallies",
    "viewer_vote",
    "report_maps",
    "elicited_emotions",
    "thread_comments",
    "unanswered_mentions",
    "active_follow_pairs",
    "recommendations_list",
    "sentiment_of_post",
}
QUERIES = _query_list()
for _query in QUERIES:
    _query.unordered = _query.key in UNORDERED


# Declared verdicts per flavour of YForum database (see the module docstring); asserted by tests/test_yweb_compat.py.
# sqlite_migrated / pg_migrated: converted from the reference (ids keep the order); *_native: ids made as ids.new_id makes them.
EXPECTED = {
    "sqlite_migrated": {
        "feed_new": ("same", ""),
        "feed_new_count": ("same", ""),
        "feed_top": ("same", ""),
        "feed_most_commented": ("same", ""),
        "feed_hot": ("same", ""),
        "comment_counts": ("same", ""),
        "share_counts": ("same", ""),
        "reaction_tallies": ("same", ""),
        "viewer_vote": ("same", ""),
        "report_maps": ("error", "ValueError"),
        "elicited_emotions": ("same", ""),
        "thread_comments": ("same", ""),
        "thread_tree": ("same", ""),
        "unanswered_mentions": ("same", ""),
        "report_count": ("same", ""),
        "current_round": ("same", ""),
        "user_by_name": ("same", ""),
        "trending_hashtags": ("same", ""),
        "trending_hashtags_narrow": ("different", ""),
        "trending_topics_narrow": ("different", ""),
        "active_follow_pairs": ("same", ""),
        "user_recent_posts": ("same", ""),
        "user_liked_posts": ("same", ""),
        "notifications": ("error", "ValueError"),
        "recommendations_list": ("same", ""),
        "sentiment_of_post": ("same", ""),
        "insert_post": ("error", "IntegrityError"),
        "insert_reaction": ("error", "IntegrityError"),
        "insert_mention": ("error", "IntegrityError"),
        "insert_follow": ("error", "IntegrityError"),
        "insert_reply_inbox_state": ("error", "IntegrityError"),
    },
    "sqlite_native": {
        "feed_new": ("different", ""),
        "feed_new_count": ("same", ""),
        "feed_top": ("order", ""),
        "feed_most_commented": ("different", ""),
        "feed_hot": ("order", ""),
        "comment_counts": ("same", ""),
        "share_counts": ("same", ""),
        "reaction_tallies": ("same", ""),
        "viewer_vote": ("same", ""),
        "report_maps": ("error", "ValueError"),
        "elicited_emotions": ("same", ""),
        "thread_comments": ("same", ""),
        "thread_tree": ("different", ""),
        "unanswered_mentions": ("same", ""),
        "report_count": ("same", ""),
        "current_round": ("same", ""),
        "user_by_name": ("same", ""),
        "trending_hashtags": ("same", ""),
        "trending_hashtags_narrow": ("different", ""),
        "trending_topics_narrow": ("different", ""),
        "active_follow_pairs": ("different", ""),
        "user_recent_posts": ("order", ""),
        "user_liked_posts": ("order", ""),
        "notifications": ("error", "ValueError"),
        "recommendations_list": ("same", ""),
        "sentiment_of_post": ("same", ""),
        "insert_post": ("error", "IntegrityError"),
        "insert_reaction": ("error", "IntegrityError"),
        "insert_mention": ("error", "IntegrityError"),
        "insert_follow": ("error", "IntegrityError"),
        "insert_reply_inbox_state": ("error", "IntegrityError"),
    },
    "pg_migrated": {
        "feed_new": ("error", "ProgrammingError"),
        "feed_new_count": ("error", "ProgrammingError"),
        "feed_top": ("error", "ProgrammingError"),
        "feed_most_commented": ("error", "ProgrammingError"),
        "feed_hot": ("error", "ProgrammingError"),
        "comment_counts": ("error", "ProgrammingError"),
        "share_counts": ("error", "ProgrammingError"),
        "reaction_tallies": ("same", ""),
        "viewer_vote": ("same", ""),
        "report_maps": ("error", "ValueError"),
        "elicited_emotions": ("same", ""),
        "thread_comments": ("same", ""),
        "thread_tree": ("same", ""),
        "unanswered_mentions": ("same", ""),
        "report_count": ("same", ""),
        "current_round": ("same", ""),
        "user_by_name": ("same", ""),
        "trending_hashtags": ("error", "ProgrammingError"),
        "trending_hashtags_narrow": ("error", "ProgrammingError"),
        "trending_topics_narrow": ("error", "ProgrammingError"),
        "active_follow_pairs": ("same", ""),
        "user_recent_posts": ("error", "ProgrammingError"),
        "user_liked_posts": ("same", ""),
        "notifications": ("error", "ProgrammingError"),
        "recommendations_list": ("same", ""),
        "sentiment_of_post": ("same", ""),
        "insert_post": ("error", "ProgrammingError"),
        "insert_reaction": ("error", "IntegrityError"),
        "insert_mention": ("error", "IntegrityError"),
        "insert_follow": ("error", "IntegrityError"),
        "insert_reply_inbox_state": ("error", "ProgrammingError"),
    },
    "pg_native": {
        "feed_new": ("error", "ProgrammingError"),
        "feed_new_count": ("error", "ProgrammingError"),
        "feed_top": ("error", "ProgrammingError"),
        "feed_most_commented": ("error", "ProgrammingError"),
        "feed_hot": ("error", "ProgrammingError"),
        "comment_counts": ("error", "ProgrammingError"),
        "share_counts": ("error", "ProgrammingError"),
        "reaction_tallies": ("same", ""),
        "viewer_vote": ("same", ""),
        "report_maps": ("error", "ValueError"),
        "elicited_emotions": ("same", ""),
        "thread_comments": ("same", ""),
        "thread_tree": ("different", ""),
        "unanswered_mentions": ("same", ""),
        "report_count": ("same", ""),
        "current_round": ("same", ""),
        "user_by_name": ("same", ""),
        "trending_hashtags": ("error", "ProgrammingError"),
        "trending_hashtags_narrow": ("error", "ProgrammingError"),
        "trending_topics_narrow": ("error", "ProgrammingError"),
        "active_follow_pairs": ("different", ""),
        "user_recent_posts": ("error", "ProgrammingError"),
        "user_liked_posts": ("order", ""),
        "notifications": ("error", "ProgrammingError"),
        "recommendations_list": ("same", ""),
        "sentiment_of_post": ("same", ""),
        "insert_post": ("error", "ProgrammingError"),
        "insert_reaction": ("error", "IntegrityError"),
        "insert_mention": ("error", "IntegrityError"),
        "insert_follow": ("error", "IntegrityError"),
        "insert_reply_inbox_state": ("error", "ProgrammingError"),
    },
}

NOTES = {
    "feed_new": "ties of one simulation time are ordered by Post.id desc; ids that carry no order change which posts reach the first page; on PostgreSQL the `== -1` of the root filter compares varchar with integer",
    "feed_new_count": "works on SQLite (the string '-1' equals -1 by column affinity); PostgreSQL: operator does not exist",
    "feed_top": "equal score and time are ordered by Post.id desc: the same rows in another order",
    "feed_most_commented": "as feed_top; the page is cut inside a group of ties, so other posts appear",
    "feed_hot": "as feed_top",
    "comment_counts": "`comment_to != -1` works on SQLite by affinity; PostgreSQL: operator does not exist",
    "share_counts": "`shared_from != -1`: as comment_counts",
    "reaction_tallies": "equality joins only: unaffected",
    "viewer_vote": "`max(Reactions.id)` is the largest id, not the latest: right here only by chance (see test_max_of_uuid_is_not_the_latest)",
    "report_maps": "`int(pid)` on a UUID raises ValueError before any SQL runs",
    "elicited_emotions": "equality joins only: unaffected",
    "thread_comments": "equality joins only: unaffected",
    "thread_tree": "the thread is read by Post.id asc and its first row is taken as the root: with ids that carry no order the root is any post of the thread",
    "unanswered_mentions": "equality joins only: unaffected",
    "report_count": "equality filter only: unaffected",
    "current_round": "day and hour order the rounds: unaffected",
    "user_by_name": "unaffected",
    "trending_hashtags": "`Post.round >= last_round - window` compares a round id with day*24+hour; with the default window every post passes on SQLite; PostgreSQL: varchar >= integer",
    "trending_hashtags_narrow": "the same with a narrow window: a UUID is compared as text with a number, so the window is silently wrong on SQLite and an error on PostgreSQL",
    "trending_topics_narrow": "as trending_hashtags_narrow",
    "active_follow_pairs": "events of one round are ordered by Follow.id and the last event of a pair wins: with unordered ids follow/unfollow of the same round can resolve the other way",
    "user_recent_posts": "order_by(desc(Post.id)): other order; PostgreSQL: the `== -1` of the root filter",
    "user_liked_posts": "order_by(desc(Post.id)): other order",
    "notifications": "`int(last_seen_reply_id)` and `int(max(Reply.id))` raise ValueError; `Reply.id > cutoff` has no meaning; PostgreSQL stops earlier at `comment_to != -1`",
    "recommendations_list": "the list of ids is text: unaffected",
    "sentiment_of_post": "unaffected",
    "insert_post": "Post(...) without id: id and seq are NOT NULL without a default; on PostgreSQL the post.created_at column is also missing because YWeb's schema ensure failed (see insert_reply_inbox_state)",
    "insert_reaction": "Reactions(...) without id: id and seq are NOT NULL without a default",
    "insert_mention": "Mentions(...) without id: id and seq are NOT NULL without a default",
    "insert_follow": "Follow(...) without id: id and seq are NOT NULL without a default",
    "insert_reply_inbox_state": "YWeb's own table has `user_id INTEGER PRIMARY KEY` and `last_seen_reply_id INTEGER`: SQLite cannot store a UUID in an integer primary key; PostgreSQL cannot create the foreign key to user_mgmt.id (varchar), so YWeb's whole schema ensure fails",
}
