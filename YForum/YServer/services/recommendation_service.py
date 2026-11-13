"""Recommendation service: ``/read`` (and, as F4 proceeds, ``/search``, ``/read_mentions``, ``/follow_suggestions``).

Behavior of ``routes/content_management.py`` and ``routes/interaction_management.py`` of YServerReddit. Every method takes
the body of the route and returns the body of the reference answer; a request the reference answers 500 raises
``InvalidRequest(500)``.

``/read`` records what it recommended in ``recommendations`` when the list is not empty. The reference writes the row
whatever the user id; here the row is written only for a user that exists, because the table references ``user_mgmt``
(the reference's SQLite does not enforce it; deviation DV-3). A request without a usable user id and a non-empty answer
fails like the reference, whose insert violates ``NOT NULL`` (500).
"""

import random
from typing import Any, Dict, List

from YForum.YServer.recommendation.content_recommender import ContentRecommender
from YForum.YServer.recommendation.follow_recommender import FollowRecommender
from YForum.YServer.recommendation.params import parse_read_request
from YForum.YServer.services.common import is_id
from YForum.YServer.services.errors import InvalidRequest

SEARCH_LIMIT = 10


class RecommendationService:
    def __init__(self, services):
        self.repo = services.recsys_repo
        self.logger = services.logger
        self.rng: random.Random = services.rng
        self.content = ContentRecommender(self.repo, self.rng, self.logger)
        self.follow = FollowRecommender(self.repo, self.rng, self.logger)

    def read(self, data: Dict[str, Any]) -> List[str]:
        """``/read``: the ids of the posts recommended to a user."""
        request = parse_read_request(data)
        current = self.repo.current_round()
        if current is None:
            raise InvalidRequest("there is no round yet", 500)
        ids = self.content.recommend(request, current)
        if ids:
            if request.uid is None:
                raise InvalidRequest("the user id is required to record recommendations", 500)
            if self.repo.get_user(request.uid) is not None:
                self.repo.add_recommendation(request.uid, ids, current["id"])
        return ids

    def _window(self, data: Any):
        """(user id, visibility threshold) of ``/search`` and ``/read_mentions``; 500 where ``int()`` fails in the reference."""
        if not isinstance(data, dict):
            raise InvalidRequest("the body must be a JSON object", 500)
        uid = data.get("uid")
        if not is_id(uid):
            raise InvalidRequest("uid must be a user id", 500)
        try:
            vround = int(data["visibility_rounds"])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise InvalidRequest("visibility_rounds must be an integer", 500)
        current = self.repo.current_round()
        if current is None:
            raise InvalidRequest("there is no round yet", 500)
        return str(uid), current["seq"] - vround

    def search(self, data: Dict[str, Any]) -> List[str]:
        """``/search``: posts of other users that carry the hashtags the user used lately (at most 10 rows, at random).

        The answer lists one id per (post, hashtag) row, so a post with two of the hashtags can appear twice.
        """
        uid, visibility = self._window(data)
        hashtags = self.repo.recent_hashtag_ids(uid, visibility, SEARCH_LIMIT)
        rows = self.repo.hashtag_post_rows(hashtags, uid, visibility)
        return self.rng.sample(rows, min(SEARCH_LIMIT, len(rows)))

    def read_mentions(self, data: Dict[str, Any]):
        """``/read_mentions``: one unanswered mention of the user, picked at random and marked answered, else 404.

        The reference skips mentions of posts hidden by a shadow ban (federation); there is no such ban here yet.
        """
        uid, visibility = self._window(data)
        candidates = self.repo.open_mentions(uid, visibility)
        if not candidates:
            return {"status": 404}
        mention = self.rng.choice(candidates)
        self.repo.mark_mention_answered(mention["id"])
        return [mention["post_id"]]

    def follow_suggestions(self, data: Dict[str, Any]) -> Dict[str, float]:
        """``/follow_suggestions``: probability of each account to be suggested to the user."""
        if not isinstance(data, dict):
            raise InvalidRequest("the body must be a JSON object", 500)
        user_id = data.get("user_id")
        if not is_id(user_id):
            raise InvalidRequest("user_id must be a user id", 500)
        try:
            n_neighbors = int(data["n_neighbors"])
            leaning_biased = int(data["leaning_biased"])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise InvalidRequest("n_neighbors and leaning_biased must be integers", 500)
        mode = data.get("mode", "random")
        try:
            return self.follow.suggest(mode, str(user_id), n_neighbors, leaning_biased)
        except ZeroDivisionError:
            raise InvalidRequest("the scores add up to zero", 500)
