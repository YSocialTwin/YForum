"""SQL implementation of the recommender queries (SQLite and PostgreSQL through SQLAlchemy Core).

The reference runs ORM queries on integer ids; here the same selections run on UUID ids and the order of the reference
(which is the autoincrement id) is ``seq`` (Q-2). Rounds are compared by number: a post is visible when the ``seq`` of its
round is at least the visibility threshold. Queries return plain dicts and ids, never ORM objects.
"""

import sqlite3
from typing import Any, Dict, List, Optional

from sqlalchemy import func, or_, select, update

from YForum.ids import new_id_for
from YForum.legacy_ids import decode_legacy_id
from YForum.YServer.classes.models import (
    NO_VALUE,
    Follow,
    Mentions,
    Post,
    Post_hashtags,
    Post_topics,
    Reactions,
    Recommendations,
    Round,
    User_interest,
    User_mgmt,
)
from YForum.YServer.federation.hidden import current_hidden
from YForum.YServer.recommendation.types import PostFilter, sql_limit
from YForum.YServer.repositories.base_repository import RecsysRepository
from YForum.YServer.repositories.sql_base import SQLRepository

P = Post.__table__
R = Round.__table__
F = Follow.__table__
U = User_mgmt.__table__
X = Reactions.__table__
PT = Post_topics.__table__
UI = User_interest.__table__
PH = Post_hashtags.__table__
M = Mentions.__table__

POST_COLUMNS = (
    P.c.id,
    P.c.seq,
    P.c.user_id,
    P.c.round,
    R.c.seq.label("round_seq"),
    P.c.reaction_count,
    P.c.thread_id,
)
MAX_EXCLUDED = 500
ORDERS = {
    "recent": (P.c.seq.desc(),),
    "popular": (P.c.reaction_count.desc(), P.c.seq.desc()),
}


def followed_subquery(viewer: Optional[str]):
    """Accounts ``viewer`` follows, as the reference's ``get_follows`` computes them.

    The storage is the reference's (``follow.user_id`` follows ``follow.follower_id``, Q-23); an account counts when the
    pair has an odd number of rows (follow, unfollow, follow, ...) and is not the viewer itself.
    """
    return (
        select(F.c.follower_id)
        .where(F.c.user_id == viewer, F.c.follower_id != viewer)
        .group_by(F.c.follower_id)
        .having(func.count() % 2 == 1)
    )


class SQLRecsysRepository(SQLRepository, RecsysRepository):
    # Databases whose round ids were made by ``legacy_ids`` may hold posts whose round has no row in ``rounds`` (the
    # golden replay does: the traces send round numbers that no ``/update_time`` created). With this switch on, such a
    # round counts by the integer its id was built from. Off for real databases, where every round has its row.
    legacy_round_ids = False

    # ------------------------------------------------------------------ helpers

    def _orphan_visible(self, session, round_column, visibility: int) -> List[str]:
        known = select(R.c.id)
        wanted = []
        for (value,) in session.execute(
            select(round_column).where(round_column.not_in(known)).distinct()
        ):
            decoded = decode_legacy_id(str(value), ("rounds",))
            if decoded and decoded[1] >= visibility:
                wanted.append(value)
        return wanted

    MAX_ROUND_LIST = 500  # visible rounds listed in an ``IN`` instead of joining ``rounds``

    def _visible(self, session, stmt, round_column, visibility: int, joined: bool = True):
        """Keep the rows whose round number is at least ``visibility``.

        ``rounds`` is joined when the query reads ``rounds.seq`` (``joined``) or the rounds are many; otherwise the
        visible rounds are looked up first (the table is small) and the rows are filtered by their round id: no filter at
        all when every round is visible, ``round IN (...)`` when a few are. Every round has its row in a real database,
        so the three forms select the same posts.
        """
        legacy = self.legacy_round_ids
        if not joined and not legacy:
            visible = list(session.scalars(select(R.c.id).where(R.c.seq >= visibility)))
            total = session.scalar(select(func.count()).select_from(R))
            if len(visible) == total:
                return stmt
            if len(visible) <= self.MAX_ROUND_LIST:
                return stmt.where(round_column.in_(visible))
        stmt = stmt.join(R, R.c.id == round_column, isouter=legacy)
        condition = R.c.seq >= visibility
        if legacy:
            orphans = self._orphan_visible(session, round_column, visibility)
            if orphans:
                condition = or_(condition, round_column.in_(orphans))
        return stmt.where(condition)

    def _post_stmt(self, session, flt: PostFilter, columns, joins=()):
        stmt = select(*columns).select_from(P)
        for table, condition in joins:
            stmt = stmt.join(table, condition)
        reads_round = any(
            c is R.c.seq or getattr(c, "element", None) is R.c.seq for c in columns
        ) or bool(joins and any(t is R for t, _ in joins))
        stmt = self._visible(session, stmt, P.c.round, flt.visibility, joined=reads_round)
        if flt.uid is not None:
            stmt = stmt.where(P.c.user_id != flt.uid)
        if flt.news_only:
            stmt = stmt.where(P.c.news_id.is_not(None))
        if flt.pages is not None:
            stmt = stmt.where(P.c.user_id.in_(flt.pages))
        if flt.top_level:
            stmt = stmt.where(P.c.comment_to == NO_VALUE)
        hidden = current_hidden()  # federation: the accounts that are dormant or left are not seen
        if hidden:
            stmt = stmt.where(P.c.user_id.not_in(hidden))
        return stmt

    @staticmethod
    def _not_hidden(column):
        """The condition that leaves out the accounts of the federation that are not active (none without a federation)."""
        hidden = current_hidden()
        return (column.not_in(hidden),) if hidden else ()

    # ------------------------------------------------------------- RecsysRepository

    def current_round(self) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.execute(select(R.c.id, R.c.seq).order_by(R.c.seq.desc()).limit(1)).first()
            return {"id": row.id, "seq": int(row.seq)} if row is not None else None

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.execute(
                select(U.c.id, U.c.seq, U.c.leaning).where(U.c.id == str(user_id))
            ).first()
            return dict(row._mapping) if row is not None else None

    def page_ids(self, leaning: Optional[str]) -> List[str]:
        with self.session() as session:
            return list(
                session.scalars(
                    select(U.c.id).where(U.c.is_page == 1, U.c.leaning == leaning).order_by(U.c.seq)
                )
            )

    def followed_ids(self, user_id: Optional[str]) -> List[str]:
        with self.session() as session:
            return list(session.scalars(followed_subquery(user_id)))

    def posts_ordered(
        self, flt, order, limit, scope=None, viewer=None, exclude_ids=()
    ) -> List[Dict[str, Any]]:
        with self.session() as session:
            stmt = self._post_stmt(session, flt, POST_COLUMNS)
            if scope == "followed":
                stmt = stmt.where(P.c.user_id.in_(followed_subquery(viewer)))
            elif scope == "others":
                stmt = stmt.where(P.c.user_id.not_in(followed_subquery(viewer)))
            excluded = list(exclude_ids)
            by_list = len(excluded) <= MAX_EXCLUDED
            if excluded and by_list:
                stmt = stmt.where(P.c.id.not_in(excluded))
            stmt = stmt.order_by(*ORDERS[order])
            bound = sql_limit(limit)
            if bound is not None:
                # a long exclusion list is applied after the query (the databases cap the number of parameters)
                stmt = stmt.limit(bound if by_list else bound + len(excluded))
            rows = [dict(row._mapping) for row in session.execute(stmt)]
            if excluded and not by_list:
                skip = set(excluded)
                rows = [row for row in rows if row["id"] not in skip]
                rows = rows if bound is None else rows[:bound]
            return rows

    def _first_column(self, session, stmt) -> List[Any]:
        """The first column of every row of ``stmt``, read with the driver's cursor.

        Building one SQLAlchemy ``Row`` per row costs more than SQLite takes to find the rows when a request reads tens of
        thousands of ids (``/read`` default mode at 10,000 users); the statement is compiled with its values inlined.
        """
        sql = str(stmt.compile(dialect=self.engine.dialect, compile_kwargs={"literal_binds": True}))
        cursor = session.connection().connection.cursor()
        try:
            cursor.execute(sql)
            return [row[0] for row in cursor.fetchall()]
        finally:
            cursor.close()

    SAMPLE_PROBES = 200  # largest sample drawn by probing random ``seq`` values; bigger ones read every candidate
    SAMPLE_ROUNDS = 6  # probing rounds before giving up on a filter that lets few posts through

    def random_post_ids(self, flt, limit, rng) -> List[str]:
        """``limit`` distinct posts passing ``flt`` in random order drawn with ``rng`` (``ORDER BY random() LIMIT``).

        A small sample is found by probing: random ``seq`` values (distinct, uniform over the range of existing posts)
        are tested against the filter through the unique ``seq`` index and the first ones that pass are kept. A uniform
        draw of positions kept when they pass is a uniform draw of the passing posts, without reading the tens of
        thousands of candidates a ``/read`` in default mode would otherwise load. A filter that lets few posts through,
        or a large or unbounded sample, reads every candidate and samples the list (same distribution).
        """
        if 0 <= limit <= self.SAMPLE_PROBES:
            found = self._probe_sample(flt, limit, rng)
            if found is not None:
                return found
        with self.session() as session:
            ids = self._first_column(
                session, self._post_stmt(session, flt, (P.c.id,)).order_by(P.c.seq)
            )
        wanted = len(ids) if limit < 0 else min(limit, len(ids))
        return rng.sample(ids, wanted)

    def _probe_sample(self, flt, wanted: int, rng) -> Optional[List[str]]:
        if wanted == 0:
            return []
        with self.session() as session:
            low, high = session.execute(select(func.min(P.c.seq), func.max(P.c.seq))).one()
            if low is None:
                return []
            span = high - low + 1
            tried: set = set()
            accepted: Dict[int, str] = {}
            order: List[int] = []
            for _ in range(self.SAMPLE_ROUNDS):
                fresh = min(max(4 * wanted, 64), span - len(tried))
                if fresh <= 0:
                    break
                batch: List[int] = []
                while len(batch) < fresh:  # distinct values not drawn before
                    draw = (
                        rng.sample(range(low, high + 1), fresh - len(batch))
                        if span < 10**6
                        else [rng.randrange(low, high + 1) for _ in range(fresh - len(batch))]
                    )
                    for value in draw:
                        if value not in tried:
                            tried.add(value)
                            batch.append(value)
                stmt = self._post_stmt(session, flt, (P.c.seq, P.c.id)).where(P.c.seq.in_(batch))
                passing = {row.seq: row.id for row in session.execute(stmt)}
                for value in batch:  # in draw order: the order of the sample is random
                    if value in passing:
                        accepted[value] = passing[value]
                        order.append(value)
                        if len(order) == wanted:
                            return [accepted[v] for v in order]
                if len(tried) >= span:  # every post was tested: fewer than ``wanted`` pass
                    return [accepted[v] for v in order]
        return None

    def add_recommendation(self, user_id: str, post_ids: List[str], round_id: str) -> str:
        row_id = new_id_for("recommendations")
        with self.session() as session:
            session.add(
                Recommendations(
                    id=row_id, user_id=user_id, post_ids="|".join(post_ids), round=round_id
                )
            )
        return row_id

    def _param_limit(self) -> int:
        """How many values one ``IN`` list may carry on this database."""
        if self.engine.dialect.name == "sqlite" and sqlite3.sqlite_version_info < (3, 32, 0):
            return 900
        return 30000

    def vote_counts(self, post_ids: List[str]) -> Dict[str, Any]:
        counts: Dict[str, Any] = {}
        unique = list(dict.fromkeys(post_ids))
        with self.session() as session:
            for start in range(0, len(unique), self._param_limit()):
                chunk = unique[start : start + self._param_limit()]
                rows = session.execute(
                    select(X.c.post_id, X.c.type, func.count(X.c.id))
                    .where(X.c.post_id.in_(chunk), X.c.type.in_(("like", "dislike")))
                    .group_by(X.c.post_id, X.c.type)
                )
                for post_id, kind, number in rows:
                    likes, dislikes = counts.get(post_id, (0, 0))
                    if kind == "like":
                        likes = int(number or 0)
                    else:
                        dislikes = int(number or 0)
                    counts[post_id] = (likes, dislikes)
        return counts

    def comment_counts(self, thread_ids: List[str]) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        unique = list(dict.fromkeys(thread_ids))
        with self.session() as session:
            for start in range(0, len(unique), self._param_limit()):
                chunk = unique[start : start + self._param_limit()]
                rows = session.execute(
                    select(P.c.thread_id, func.count(P.c.id))
                    .where(P.c.thread_id.in_(chunk), P.c.comment_to != NO_VALUE)
                    .group_by(P.c.thread_id)
                )
                for thread_id, number in rows:
                    counts[thread_id] = int(number or 0)
        return counts

    def _scope(self, stmt, column, scope: Optional[str], viewer: Optional[str]):
        if scope == "followed":
            return stmt.where(column.in_(followed_subquery(viewer)))
        if scope == "others":
            return stmt.where(column.not_in(followed_subquery(viewer)))
        return stmt

    def common_interest_posts(self, flt, user_id, scope, limit) -> List[str]:
        matches = func.count(PT.c.topic_id).label("matches")
        with self.session() as session:
            mine = select(UI.c.interest_id).where(UI.c.user_id == user_id).distinct()
            stmt = self._post_stmt(
                session, flt, (P.c.id, matches), joins=((PT, P.c.id == PT.c.post_id),)
            ).where(PT.c.topic_id.in_(mine))
            stmt = self._scope(stmt, P.c.user_id, scope, user_id)
            stmt = stmt.group_by(P.c.id, P.c.seq).order_by(matches.desc(), P.c.seq.desc())
            bound = sql_limit(limit)
            if bound is not None:
                stmt = stmt.limit(bound)
            return [row.id for row in session.execute(stmt)]

    def _common_users(self, user_id: Optional[str], scope: str):
        """Users that share an interest with ``user_id`` (itself excluded), split into followed and not followed."""
        mine = select(UI.c.interest_id).where(UI.c.user_id == user_id)
        stmt = select(UI.c.user_id).where(UI.c.user_id != user_id, UI.c.interest_id.in_(mine))
        return self._scope(stmt, UI.c.user_id, scope, user_id).group_by(UI.c.user_id)

    def posts_by_reactions(self, flt, users, types, limit) -> List[str]:
        """The reactions of ``users`` are counted per post first (one pass over ``reactions``) and only then joined to the
        posts that pass ``flt``: the same rows as joining first, in a third less time at 10,000 users.
        """
        kind, *args = users
        with self.session() as session:
            who = list(args[0]) if kind == "ids" else self._common_users(args[0], args[1])
            counted = (
                select(X.c.post_id.label("post_id"), func.count(X.c.user_id).label("total"))
                .where(X.c.user_id.in_(who), X.c.type.in_(list(types)))
                .group_by(X.c.post_id)
                .subquery()
            )
            stmt = self._post_stmt(
                session, flt, (P.c.id,), joins=((counted, P.c.id == counted.c.post_id),)
            ).order_by(counted.c.total.desc(), P.c.seq.desc())
            bound = sql_limit(limit)
            if bound is not None:
                stmt = stmt.limit(bound)
            return list(session.scalars(stmt))

    def fallback_posts(self, flt, limit) -> List[str]:
        with self.session() as session:
            stmt = self._post_stmt(session, flt, (P.c.id,)).order_by(P.c.seq)
            bound = sql_limit(limit)
            if bound is not None:
                stmt = stmt.limit(bound)
            return list(session.scalars(stmt))

    def similar_user_ids(self, user_id: str, limit: int) -> List[str]:
        """The reference ranks users by a similarity score, but writes the query as an aggregate (``sum(...)``) without
        ``GROUP BY``: it returns one row, whose bare ``user.id`` SQLite takes from the first row scanned. The user that
        answers is therefore the first one (lowest ``seq``) other than ``user_id``, whatever the profiles are, and
        ``LIMIT limit`` is applied to that single row (Q-24: replicated, not improved).
        """
        bound = sql_limit(limit)
        if bound == 0:
            return []
        with self.session() as session:
            first = session.scalar(
                select(U.c.id)
                .where(U.c.id != str(user_id), *self._not_hidden(U.c.id))
                .order_by(U.c.seq)
                .limit(1)
            )
        return [first] if first is not None else []

    def posts_by_authors(self, flt, user_ids, limit) -> List[str]:
        with self.session() as session:
            stmt = self._post_stmt(session, flt, (P.c.id,)).where(P.c.user_id.in_(list(user_ids)))
            stmt = stmt.order_by(P.c.seq.desc())
            bound = sql_limit(limit)
            if bound is not None:
                stmt = stmt.limit(bound)
            return list(session.scalars(stmt))

    def recent_hashtag_ids(self, user_id, visibility, limit) -> List[str]:
        """The reference reads ``hashtags`` with ``LIMIT`` and no ``ORDER BY``: SQLite answers in id order, which is the
        order the hashtags were created, i.e. first used. ``hashtags`` has no ``seq``: the first-use order is rebuilt as the
        lowest ``seq`` of a post carrying the hashtag (Q-25)."""
        with self.session() as session:
            mine = self._visible(
                session,
                select(P.c.id).select_from(P).where(P.c.user_id == str(user_id)),
                P.c.round,
                visibility,
            )
            used = [
                row[0]
                for row in session.execute(select(PH.c.hashtag_id).where(PH.c.post_id.in_(mine)))
            ]
            used = list(dict.fromkeys(used))
            if not used:
                return []
            first = (
                select(PH.c.hashtag_id, func.min(P.c.seq).label("first"))
                .select_from(PH.join(P, P.c.id == PH.c.post_id))
                .where(PH.c.hashtag_id.in_(used), *self._not_hidden(P.c.user_id))
                .group_by(PH.c.hashtag_id)
                .order_by("first", PH.c.hashtag_id)
            )
            bound = sql_limit(limit)
            if bound is not None:
                first = first.limit(bound)
            return [row.hashtag_id for row in session.execute(first)]

    def hashtag_post_rows(self, hashtag_ids, user_id, visibility) -> List[str]:
        if not hashtag_ids:
            return []
        with self.session() as session:
            stmt = (
                select(PH.c.post_id)
                .select_from(PH.join(P, P.c.id == PH.c.post_id))
                .where(
                    PH.c.hashtag_id.in_(list(hashtag_ids)),
                    P.c.user_id != str(user_id),
                    *self._not_hidden(P.c.user_id),
                )
            )
            stmt = self._visible(session, stmt, P.c.round, visibility)
            return list(session.scalars(stmt))

    def open_mentions(self, user_id, visibility) -> List[Dict[str, Any]]:
        with self.session() as session:
            stmt = select(M.c.id, M.c.post_id).where(M.c.user_id == str(user_id), M.c.answered == 0)
            hidden = current_hidden()
            if hidden:  # the mentions in the posts of an account that is not seen are not offered
                stmt = stmt.where(M.c.post_id.not_in(select(P.c.id).where(P.c.user_id.in_(hidden))))
            stmt = self._visible(session, stmt.select_from(M), M.c.round, visibility).order_by(
                M.c.seq
            )
            return [dict(row._mapping) for row in session.execute(stmt)]

    def mark_mention_answered(self, mention_id) -> None:
        with self.session() as session:
            session.execute(update(M).where(M.c.id == mention_id).values(answered=1))
            session.commit()

    # ------------------------------------------------------------------ follow suggestions

    CHUNK = 500  # ids per ``IN`` list

    def user_ids_in_order(self) -> List[str]:
        with self.session() as session:
            return list(
                session.scalars(select(U.c.id).where(*self._not_hidden(U.c.id)).order_by(U.c.seq))
            )

    def user_leanings(self, user_ids) -> Dict[str, Optional[str]]:
        found: Dict[str, Optional[str]] = {}
        ids = list(user_ids)
        with self.session() as session:
            for start in range(0, len(ids), self.CHUNK):
                part = ids[start : start + self.CHUNK]
                for row in session.execute(select(U.c.id, U.c.leaning).where(U.c.id.in_(part))):
                    found[row.id] = row.leaning
        return found

    def top_followed(self, limit) -> List[Any]:
        """Reference: ``GROUP BY follower_id ORDER BY count DESC LIMIT n`` (ties: the higher id first, as the sort of the
        grouped rows leaves them in SQLite; ``seq`` of the account stands for the id)."""
        total = func.count(F.c.user_id)
        stmt = (
            select(F.c.follower_id, total.label("total"))
            .select_from(F.join(U, U.c.id == F.c.follower_id))
            .where(
                F.c.action == "follow",
                *self._not_hidden(F.c.user_id),
                *self._not_hidden(F.c.follower_id),
            )
            .group_by(F.c.follower_id, U.c.seq)
            .order_by(total.desc(), U.c.seq.desc())
        )
        bound = sql_limit(limit)
        if bound is not None:
            stmt = stmt.limit(bound)
        with self.session() as session:
            return [(row.follower_id, int(row.total)) for row in session.execute(stmt)]

    def follow_edges(self, user_ids) -> List[Any]:
        rows = []
        ids = list(user_ids)
        with self.session() as session:
            for start in range(0, len(ids), self.CHUNK):
                part = ids[start : start + self.CHUNK]
                stmt = select(F.c.seq, F.c.user_id, F.c.follower_id).where(
                    F.c.user_id.in_(part),
                    F.c.action == "follow",
                    *self._not_hidden(F.c.user_id),
                    *self._not_hidden(F.c.follower_id),
                )
                rows.extend(tuple(row) for row in session.execute(stmt))
        rows.sort()
        return [(user, follower) for _, user, follower in rows]

    def follow_row_counts(self, user_ids) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        ids = list(user_ids)
        with self.session() as session:
            for start in range(0, len(ids), self.CHUNK):
                part = ids[start : start + self.CHUNK]
                stmt = (
                    select(F.c.user_id, func.count())
                    .where(F.c.user_id.in_(part))
                    .group_by(F.c.user_id)
                )
                counts.update({user: int(n) for user, n in session.execute(stmt)})
        return counts

    def fingerprint(self) -> str:
        """A short string that changes whenever data the recommender queries read changes (the cache key of the Redis variant)."""
        parts = []
        with self.session() as session:
            for table in (P, X, F, M, R, U):
                parts.append(session.scalar(select(func.max(table.c.seq))))
            for table in (UI, PT, PH, P):
                parts.append(session.scalar(select(func.count()).select_from(table)))
            parts.append(session.scalar(select(func.sum(P.c.reaction_count))))
            parts.append(session.scalar(select(func.sum(M.c.answered))))
            parts.append(session.scalar(select(func.sum(F.c.seq))))
        return ".".join(str(x) for x in parts)


# Indexes that make the recommender queries of a large forum (10,000 users and more) fast. The reference has none:
# they are entry A-19 of ``tests/parity/schema_allowlist.md`` (Q-28, DV-5). The server creates them at start-up and after a
# database change (``CREATE INDEX IF NOT EXISTS``, idempotent); ``ServiceConfig(extra={"recsys_indexes": False})``, the
# key ``recsys_indexes`` of the simulation configuration or ``YFORUM_RECSYS_INDEXES=0`` turns that off (diagnostics).
PERFORMANCE_INDEXES = (
    ("ix_recsys_post_popularity", "post", ("reaction_count", "seq")),
    ("ix_recsys_post_user", "post", ("user_id", "seq")),
    ("ix_recsys_post_thread", "post", ("thread_id",)),
    ("ix_recsys_reactions_post", "reactions", ("post_id", "type")),
    ("ix_recsys_reactions_user", "reactions", ("user_id",)),
    ("ix_recsys_follow_user", "follow", ("user_id", "follower_id")),
    ("ix_recsys_follow_follower", "follow", ("follower_id",)),
    ("ix_recsys_post_topics_post", "post_topics", ("post_id",)),
    ("ix_recsys_user_interest_user", "user_interest", ("user_id",)),
    ("ix_recsys_user_interest_interest", "user_interest", ("interest_id",)),
)


def ensure_performance_indexes(engine) -> List[str]:
    """Create the indexes of ``PERFORMANCE_INDEXES`` that do not exist yet; the names handled.

    A table or column that the database does not have (an empty or foreign database) is skipped, not an error.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    created = []
    with engine.begin() as conn:
        for name, table, columns in PERFORMANCE_INDEXES:
            if table not in tables or not set(columns) <= {
                c["name"] for c in inspector.get_columns(table)
            }:
                continue
            cols = ", ".join(f'"{c}"' for c in columns)
            conn.execute(text(f'CREATE INDEX IF NOT EXISTS "{name}" ON "{table}" ({cols})'))
            created.append(name)
    return created
