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
from YForum.YServer.recommendation.params import parse_read_request
from YForum.YServer.services.errors import InvalidRequest


class RecommendationService:
    def __init__(self, services):
        self.repo = services.recsys_repo
        self.logger = services.logger
        self.rng: random.Random = services.rng
        self.content = ContentRecommender(self.repo, self.rng, self.logger)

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
