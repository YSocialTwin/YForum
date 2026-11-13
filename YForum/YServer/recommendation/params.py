"""Reading the body of ``/read`` as the reference does (``routes/content_management.py``, ``read``).

Every conversion keeps the reference's Python semantics, failures included: ``int(...)`` and ``float(...)`` of the same
JSON values, the same fall-backs (``limit`` 10 when it cannot be read, ``followers_ratio`` 1, an unreadable user id is
"no user"), the same truncation of the follower quota. A body the reference answers 500 raises ``InvalidRequest(500)``.
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional

from YForum.YServer.recommendation.hot_rank import (
    HOT_LONGTAIL_J1,
    HOT_LONGTAIL_J2,
    HOT_LONGTAIL_VOTE_THRESH1,
    HOT_LONGTAIL_VOTE_THRESH2,
)
from YForum.YServer.services.common import is_id
from YForum.YServer.services.errors import InvalidRequest

DEFAULT_LIMIT = 10
CANDIDATE_CAP = 4000
CANDIDATE_FLOOR = 400
CANDIDATE_FACTOR = 12


@dataclass
class ReadRequest:
    """The parameters of one ``/read`` call."""

    limit: int
    mode: Any
    visibility_rounds: int
    uid: Optional[str]
    followers_ratio: float
    articles: bool
    raw: Dict[str, Any]

    @property
    def follower_limit(self) -> int:
        """Posts asked from the accounts the user follows (``int(limit * ratio)`` when the ratio is below 1)."""
        if self.followers_ratio < 1:
            return int(self.limit * self.followers_ratio)
        return self.limit

    @property
    def additional_limit(self) -> int:
        """Posts asked from everybody else (0 when the ratio is 1 or more)."""
        if self.followers_ratio < 1:
            return self.limit - int(self.limit * self.followers_ratio)
        return 0

    @property
    def candidate_limit(self) -> int:
        """Size of the pool the ranked modes sort (``min(4000, max(limit * 12, 400))``)."""
        return min(CANDIDATE_CAP, max(int(self.limit) * CANDIDATE_FACTOR, CANDIDATE_FLOOR))


def parse_read_request(data: Any) -> ReadRequest:
    """``ReadRequest`` of a body; ``InvalidRequest(500)`` where the reference raises."""
    if not isinstance(data, dict):
        raise InvalidRequest("the body must be a JSON object", 500)
    try:
        limit = int(data["limit"])
    except Exception:
        limit = DEFAULT_LIMIT
    if "mode" not in data:
        raise InvalidRequest("missing field mode", 500)
    mode = data["mode"]
    try:
        visibility_rounds = int(data["visibility_rounds"])
    except (KeyError, TypeError, ValueError, OverflowError):
        raise InvalidRequest("visibility_rounds must be an integer", 500)
    uid = data.get("uid")
    if not is_id(uid):
        uid = None  # the reference: int(uid) failed, so the user is None
    try:
        followers_ratio = float(data["followers_ratio"])
    except Exception:
        followers_ratio = 1
    articles = bool(data.get("articles") or data.get("article"))
    request = ReadRequest(limit, mode, visibility_rounds, uid, followers_ratio, articles, data)
    try:
        request.follower_limit  # int() of an infinite product raises in the reference too
    except (OverflowError, ValueError):
        raise InvalidRequest("followers_ratio out of range", 500)
    return request


@dataclass
class HotParams:
    """Tuning of the ``hot`` mode with the reference's fall-backs for values it cannot use."""

    round_decay: float
    vote_thresh1: int
    vote_thresh2: int
    j1: float
    j2: float


def parse_hot_params(data: Dict[str, Any]) -> HotParams:
    try:
        round_decay = float(data.get("round_decay", 12.0))
    except Exception:
        round_decay = 12.0
    if round_decay <= 0:
        round_decay = 12.0
    try:
        vote_thresh1 = int(data.get("hot_vote_thresh1", HOT_LONGTAIL_VOTE_THRESH1))
    except Exception:
        vote_thresh1 = HOT_LONGTAIL_VOTE_THRESH1
    try:
        vote_thresh2 = int(data.get("hot_vote_thresh2", HOT_LONGTAIL_VOTE_THRESH2))
    except Exception:
        vote_thresh2 = HOT_LONGTAIL_VOTE_THRESH2
    try:
        j1 = float(data.get("hot_longtail_j1", HOT_LONGTAIL_J1))
    except Exception:
        j1 = HOT_LONGTAIL_J1
    try:
        j2 = float(data.get("hot_longtail_j2", HOT_LONGTAIL_J2))
    except Exception:
        j2 = HOT_LONGTAIL_J2
    if vote_thresh1 < 0:
        vote_thresh1 = HOT_LONGTAIL_VOTE_THRESH1
    if vote_thresh2 < vote_thresh1:
        vote_thresh2 = HOT_LONGTAIL_VOTE_THRESH2
    if j1 < 0:
        j1 = HOT_LONGTAIL_J1
    if j2 < 0:
        j2 = HOT_LONGTAIL_J2
    return HotParams(round_decay, vote_thresh1, vote_thresh2, j1, j2)
