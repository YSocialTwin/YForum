"""Content recommender: the modes of ``/read`` over the repository of recommender queries.

Same role as ``ContentRecommender`` of YSimulator (``YServer/recommendation/content_recommender.py``): one object that
knows every mode, takes the parsed request and answers a list of post ids. The modes are the 13 of the reference
(``routes/content_management.py``, ``read``); an unknown mode behaves like ``default`` (random order), as there. The
rules for ties are in ``tests/parity/recsys-tiebreak.md``: they are part of the dynamics and are replicated, not improved.

Randomness is injected (``rng``, a ``random.Random``): the reference uses SQLite's ``random()``, which cannot be seeded.
"""

import logging
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from YForum.legacy_ids import decode_legacy_id
from YForum.YServer.recommendation.hot_rank import (
    hot_base_score,
    hot_longtail_boost,
    hot_stable_uniform_0_1,
)
from YForum.YServer.recommendation.params import ReadRequest, parse_hot_params
from YForum.YServer.recommendation.types import PostFilter
from YForum.YServer.services.errors import InvalidRequest

MODE_HANDLERS: Dict[str, Callable] = {}


def mode(name: str):
    """Register a method of ``ContentRecommender`` as the handler of a mode of ``/read``."""

    def register(function: Callable) -> Callable:
        MODE_HANDLERS[name] = function
        return function

    return register


@dataclass
class ReadContext:
    """What every mode needs, computed once per request."""

    request: ReadRequest
    visibility: int
    current_seq: int
    user: Optional[dict]
    pages: List[str] = field(default_factory=list)

    @property
    def uid(self) -> Optional[str]:
        return self.request.uid

    @property
    def articles(self) -> bool:
        return self.request.articles

    # The filters of the reference's queries (they differ in whether the user's own posts are excluded, see the
    # tie-break document): ``plain`` is ``Post.round >= v`` plus either the user exclusion or, for articles, the news
    # posts of the pages that share the user's leaning (and no exclusion).
    def plain(self, top_level: bool = False) -> PostFilter:
        if self.articles:
            return PostFilter(
                self.visibility, news_only=True, pages=self.pages, top_level=top_level
            )
        return PostFilter(self.visibility, uid=self.uid, top_level=top_level)

    def followers(self) -> PostFilter:
        """Candidates of the follower modes: the user's posts are always out, articles also restrict to the pages."""
        return PostFilter(
            self.visibility,
            uid=self.uid,
            news_only=self.articles,
            pages=self.pages if self.articles else None,
        )


class ContentRecommender:
    """All the modes of ``/read``; ``recommend`` returns the ids the reference would."""

    def __init__(self, repo, rng: Optional[random.Random] = None, logger=None):
        self.repo = repo
        self.rng = rng or random.Random(0)
        self.logger = logger or logging.getLogger("YForum.recommender")

    @staticmethod
    def mode_names() -> List[str]:
        return sorted(MODE_HANDLERS)

    def context(self, request: ReadRequest, current: Dict) -> ReadContext:
        """Visibility threshold and, for the articles mode, the pages that share the user's leaning."""
        user = self.repo.get_user(request.uid) if request.uid is not None else None
        pages: List[str] = []
        if request.articles and user is not None:
            pages = self.repo.page_ids(user["leaning"])
        return ReadContext(
            request=request,
            visibility=current["seq"] - request.visibility_rounds,
            current_seq=current["seq"],
            user=user,
            pages=pages,
        )

    def recommend(self, request: ReadRequest, current: Dict) -> List[str]:
        ctx = self.context(request, current)
        name = request.mode if isinstance(request.mode, str) else None
        handler = MODE_HANDLERS.get(name) if name is not None else None
        if handler is None:
            handler = MODE_HANDLERS["default"]
        return handler(self, ctx)

    # ------------------------------------------------------------------ modes

    @mode("default")
    def _default(self, ctx: ReadContext) -> List[str]:
        """Random order (``ORDER BY random() LIMIT n``)."""
        return self.repo.random_post_ids(ctx.plain(), ctx.request.limit, self.rng)

    @mode("rchrono")
    def _rchrono(self, ctx: ReadContext) -> List[str]:
        """Newest first (id descending in the reference, ``seq`` descending here)."""
        rows = self.repo.posts_ordered(ctx.plain(), "recent", ctx.request.limit)
        return [row["id"] for row in rows]

    @mode("rchrono_popularity")
    def _rchrono_popularity(self, ctx: ReadContext) -> List[str]:
        """Most reactions first, ties newest first."""
        rows = self.repo.posts_ordered(ctx.plain(), "popular", ctx.request.limit)
        return [row["id"] for row in rows]

    def _followers_mode(self, ctx: ReadContext, order: str) -> List[str]:
        """Posts of followed accounts first (quota ``followers_ratio``), completed with posts of everybody else."""
        request = ctx.request
        flt = ctx.followers()
        first = self.repo.posts_ordered(
            flt, order, request.follower_limit, scope="followed", viewer=ctx.uid
        )
        ids = [row["id"] for row in first]
        if request.additional_limit != 0:
            # do not repeat the posts already taken from followed accounts
            more = self.repo.posts_ordered(flt, order, request.additional_limit, exclude_ids=ids)
            ids += [row["id"] for row in more]
        return ids

    @mode("rchrono_followers")
    def _rchrono_followers(self, ctx: ReadContext) -> List[str]:
        return self._followers_mode(ctx, "recent")

    @mode("rchrono_followers_popularity")
    def _rchrono_followers_popularity(self, ctx: ReadContext) -> List[str]:
        return self._followers_mode(ctx, "popular")

    # ------------------------------------------------------- ranked modes (candidate pool sorted here)

    def _pool(self, ctx: ReadContext) -> List[dict]:
        """The threads the ranked modes sort: newest first, ``min(4000, max(12 * limit, 400))`` of them."""
        return self.repo.posts_ordered(
            ctx.plain(top_level=True), "recent", ctx.request.candidate_limit
        )

    @staticmethod
    def _top_ids(ranked: List[tuple], limit: int) -> List[str]:
        """``ranked`` is ``(score, seq, id)``; best first, ties newest first (``sort(reverse=True)`` on the pair)."""
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in ranked[:limit]]

    @mode("top")
    def _top(self, ctx: ReadContext) -> List[str]:
        """Net votes (likes minus dislikes) of the threads, ties newest first."""
        pool = self._pool(ctx)
        votes = self.repo.vote_counts([row["id"] for row in pool])
        ranked = []
        for row in pool:
            likes, dislikes = votes.get(row["id"], (0, 0))
            ranked.append((likes - dislikes, row["seq"], row["id"]))
        return self._top_ids(ranked, ctx.request.limit)

    def _viewer_number(self, ctx: ReadContext) -> int:
        """The integer the hot jitter hashes for the viewer: its ``seq``; an unknown id counts by its legacy number."""
        if ctx.user is not None:
            return int(ctx.user["seq"])
        decoded = decode_legacy_id(ctx.uid, ("user_mgmt",)) if ctx.uid is not None else None
        return decoded[1] if decoded else -1

    @staticmethod
    def _round_number(row: dict) -> int:
        number = row.get("round_seq")
        if number is None:
            decoded = decode_legacy_id(str(row.get("round")), ("rounds",))
            number = decoded[1] if decoded else 0
        return int(number)

    @mode("hot")
    def _hot(self, ctx: ReadContext) -> List[str]:
        """Reddit-style score ``sign * log10(|net| + 1) + round / decay`` plus a deterministic jitter for new threads."""
        tuning = parse_hot_params(ctx.request.raw)
        pool = self._pool(ctx)
        votes = self.repo.vote_counts([row["id"] for row in pool])
        viewer = self._viewer_number(ctx)
        ranked = []
        for row in pool:
            likes, dislikes = votes.get(row["id"], (0, 0))
            base = hot_base_score(
                likes - dislikes, self._round_number(row), round_decay=tuning.round_decay
            )
            jitter = hot_stable_uniform_0_1(viewer, ctx.current_seq, int(row["seq"]))
            boost = hot_longtail_boost(
                likes,
                dislikes,
                u01=jitter,
                vote_thresh1=tuning.vote_thresh1,
                vote_thresh2=tuning.vote_thresh2,
                j1=tuning.j1,
                j2=tuning.j2,
            )
            ranked.append((base + boost, row["seq"], row["id"]))
        return self._top_ids(ranked, ctx.request.limit)

    def _comment_counts(self, pool: List[dict]) -> Dict[str, int]:
        return self.repo.comment_counts([row["thread_id"] or row["id"] for row in pool])

    @mode("most_commented")
    def _most_commented(self, ctx: ReadContext) -> List[str]:
        """Threads by number of comments (all of them, not only the visible ones), ties newest first."""
        pool = self._pool(ctx)
        counts = self._comment_counts(pool)
        ranked = [
            (counts.get(row["thread_id"] or row["id"], 0), row["seq"], row["id"]) for row in pool
        ]
        return self._top_ids(ranked, ctx.request.limit)

    @mode("rchrono_comments")
    def _rchrono_comments(self, ctx: ReadContext) -> List[str]:
        """Threads by comments (ties newest first); threads of followed accounts fill the follower quota."""
        request = ctx.request
        followed = set(self.repo.followed_ids(ctx.uid))
        pool = self._pool(ctx)
        counts = self._comment_counts(pool)
        ranked = sorted(
            pool,
            key=lambda row: (counts.get(row["thread_id"] or row["id"], 0), row["seq"]),
            reverse=True,
        )
        first = [row for row in ranked if row["user_id"] in followed][: request.follower_limit]
        ids = [row["id"] for row in first]
        if request.additional_limit != 0:
            taken = set(ids)
            rest = [row for row in ranked if row["id"] not in taken][: request.additional_limit]
            ids += [row["id"] for row in rest]
        return ids

    # ---------------------------------------------------------------- interest modes

    @mode("common_interests")
    def _common_interests(self, ctx: ReadContext) -> List[str]:
        """Posts on topics the user is interested in: most matching topics first, ties newest first."""
        request = ctx.request
        flt = PostFilter(ctx.visibility, uid=ctx.uid, news_only=ctx.articles)
        ids = self.repo.common_interest_posts(flt, ctx.uid, "followed", request.follower_limit)
        if (
            request.additional_limit > 0
        ):  # strictly: the reference tests ``> 0`` here, ``!= 0`` elsewhere
            ids += self.repo.common_interest_posts(flt, ctx.uid, "others", request.additional_limit)
        return ids

    @mode("common_user_interests")
    def _common_user_interests(self, ctx: ReadContext) -> List[str]:
        """Posts reacted to by users who share interests with the user (followed accounts first).

        When no such post exists the reference falls back to the oldest visible posts, separately for each of the two
        lists: a user without interests therefore gets the same posts twice (``[1, 2, 1, 2]`` in the golden traces).
        """
        request = ctx.request
        flt = PostFilter(ctx.visibility, news_only=ctx.articles)
        ids: List[str] = []
        for scope, limit in (
            ("followed", request.follower_limit),
            ("others", request.additional_limit),
        ):
            if limit == 0:
                continue
            found = self.repo.posts_by_reactions(
                flt, ("common", ctx.uid, scope), ("like", "dislike"), limit
            )
            ids += found if found else self.repo.fallback_posts(flt, limit)
        return ids

    # ------------------------------------------------------------ similar-user modes

    def _similar_users(self, ctx: ReadContext) -> List[str]:
        """Users "similar" to the viewer; the reference raises (500) when the viewer does not exist."""
        if ctx.user is None:
            raise InvalidRequest(f"user {ctx.uid} does not exist", 500)
        return self.repo.similar_user_ids(ctx.uid, ctx.request.limit)

    @mode("similar_users_react")
    def _similar_users_react(self, ctx: ReadContext) -> List[str]:
        """Posts liked by similar users (most likes first, ties newest first); the oldest posts when there are none."""
        similar = self._similar_users(ctx)
        flt = PostFilter(ctx.visibility, news_only=ctx.articles)
        limit = ctx.request.limit
        found = self.repo.posts_by_reactions(flt, ("ids", similar), ("like",), limit)
        return found if found else self.repo.fallback_posts(flt, limit)

    @mode("similar_users_posts")
    def _similar_users_posts(self, ctx: ReadContext) -> List[str]:
        """Posts written by similar users, newest first."""
        similar = self._similar_users(ctx)
        flt = PostFilter(ctx.visibility, news_only=ctx.articles)
        return self.repo.posts_by_authors(flt, similar, ctx.request.limit)
