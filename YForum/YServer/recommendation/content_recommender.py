"""Content recommender: the modes of ``/read`` over the repository of recommender queries.

Same role as ``ContentRecommender`` of YSimulator (``YServer/recommendation/content_recommender.py``): one object that
knows every mode, takes the parsed request and answers a list of post ids. The modes are the 13 of the reference
(``routes/content_management.py``, ``read``); an unknown mode behaves like ``default`` (random order), as there. The
rules for ties are in ``docs/parity/recsys-tiebreak.md``: they are part of the dynamics and are replicated, not improved.

Randomness is injected (``rng``, a ``random.Random``): the reference uses SQLite's ``random()``, which cannot be seeded.
"""

import logging
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from YForum.YServer.recommendation.params import ReadRequest
from YForum.YServer.recommendation.types import PostFilter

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
