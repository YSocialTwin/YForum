"""Content recommender descriptors: the parameters of a ``/read`` request, nothing else.

The reference client classes (``y_client/recsys/ContentRecSys.py``) also sent the HTTP requests; in YForum the server is
reached through the orchestrator, so a recommender here only says *what to ask*: its ``name`` (stored in the user's
``recsys_type``) and ``params`` (the body of ``/read``, ``/search`` and ``/read_mentions``). Names, defaults and parameters
are those of the reference classes (``tests/test_client_recsys.py`` compares them with the reference when it is checked out).
"""

from typing import Any, Dict, Optional


class ContentRecSys:
    """The default content recommender (random posts of the window)."""

    name = "ContentRecSys"
    mode = "default"

    def __init__(self, n_posts: int = 10, visibility_rounds: int = 36):
        self.params: Dict[str, Any] = {
            "limit": n_posts,
            "mode": self.mode,
            "visibility_rounds": visibility_rounds,
        }

    def add_user_id(self, uid: Optional[str]) -> None:
        """Record the user the requests are made for."""
        self.params["uid"] = uid

    def request(self, user_id: Optional[str] = None, articles: bool = False) -> Dict[str, Any]:
        """Body of a ``/read`` request (a copy: the flag ``articles`` never sticks to the descriptor)."""
        body = dict(self.params)
        if user_id is not None:
            body["uid"] = user_id
        if articles:
            body["articles"] = True
        else:
            body.pop("articles", None)
        return body

    def search_request(self) -> Dict[str, Any]:
        """Body of ``/search`` and ``/read_mentions`` (the reference sends the same parameters)."""
        return dict(self.params)


class _Followers(ContentRecSys):
    def __init__(
        self, n_posts: int = 10, followers_ratio: float = 0.6, visibility_rounds: int = 36
    ):
        super().__init__(n_posts, visibility_rounds)
        self.params = {
            "limit": n_posts,
            "followers_ratio": followers_ratio,
            "mode": self.mode,
            "visibility_rounds": visibility_rounds,
        }


class ReverseChrono(ContentRecSys):
    name, mode = "ReverseChrono", "rchrono"


class ReverseChronoPopularity(ContentRecSys):
    name, mode = "ReverseChronoPopularity", "rchrono_popularity"


class ReverseChronoFollowers(_Followers):
    name, mode = "ReverseChronoFollowers", "rchrono_followers"


class ReverseChronoFollowersPopularity(_Followers):
    name, mode = "ReverseChronoFollowersPopularity", "rchrono_followers_popularity"


class ReverseChronoComments(_Followers):
    name, mode = "ReverseChronoComments", "rchrono_comments"


class CommonInterests(_Followers):
    name, mode = "CommonInterests", "common_interests"


class CommonUserInterests(_Followers):
    name, mode = "CommonUserInterests", "common_user_interests"


class TopRanking(ContentRecSys):
    name, mode = "TopRanking", "top"


class MostCommented(ContentRecSys):
    name, mode = "MostCommented", "most_commented"


class SimilarUsersReactions(ContentRecSys):
    name, mode = "SimilarUsersReactions", "similar_users_react"


class SimilarUsersPosts(ContentRecSys):
    name, mode = "SimilarUsersPosts", "similar_users_posts"


class HotRanking(ContentRecSys):
    """Reddit-style hot ranking; the extra parameters tune the decay and the long-tail jitter of the server."""

    name, mode = "HotRanking", "hot"

    def __init__(
        self,
        n_posts: int = 10,
        visibility_rounds: int = 36,
        round_decay: float = 12,
        hot_vote_thresh1: int = 3,
        hot_vote_thresh2: int = 8,
        hot_longtail_j1: float = 0.45,
        hot_longtail_j2: float = 0.20,
    ):
        super().__init__(n_posts, visibility_rounds)
        self.params.update(
            round_decay=round_decay,
            hot_vote_thresh1=hot_vote_thresh1,
            hot_vote_thresh2=hot_vote_thresh2,
            hot_longtail_j1=hot_longtail_j1,
            hot_longtail_j2=hot_longtail_j2,
        )


CONTENT_RECSYS = {
    cls.name: cls
    for cls in (
        ContentRecSys,
        ReverseChrono,
        ReverseChronoPopularity,
        ReverseChronoFollowers,
        ReverseChronoFollowersPopularity,
        ReverseChronoComments,
        CommonInterests,
        CommonUserInterests,
        SimilarUsersReactions,
        SimilarUsersPosts,
        HotRanking,
        TopRanking,
        MostCommented,
    )
}
