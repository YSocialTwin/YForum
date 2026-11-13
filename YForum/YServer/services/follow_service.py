"""Follow service: follow and unfollow edges, the state of a relationship, the list of ``/followers``.

Behavior of ``routes/interaction_management.py`` of YServerReddit, quirks included (Q-23):

* "A follows B" is stored as ``follow(user_id=A, follower_id=B)``: the column names are the other way round with
  respect to the route names. ``/followers`` of A therefore lists the accounts A follows, and its ``username`` field is
  always the name of the account asked about, not of the listed one. YWeb reads the same table with the same
  convention, so the storage is kept.
* an edge is added only when it changes the state: following twice, unfollowing without a follow and following
  oneself are no-ops answered 200; any other ``action`` word (``mute``) is stored as written.
* the most recent edge of a pair is the last one inserted (``seq``); the reference orders by the round column, which is
  the same while rounds are submitted in order (Q-22).
"""

from typing import Any, Dict, List

from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest


class FollowService:
    def __init__(self, services):
        self.repo = services.follow_repo
        self.users = services.user_repo

    def _user(self, user_id: Any) -> Dict[str, Any]:
        user = self.users.get_user(user_id) if is_id(user_id) else None
        if user is None:
            raise InvalidRequest("user not found", 500)
        return user

    def add_follow(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/follow``: ``{"status": 200}`` (plus ``follow_id`` when an edge was added)."""
        user_id = require_key(data, "user_id")
        target = require_key(data, "target")
        action = require_key(data, "action")
        tid = require_id(require_key(data, "tid"), "tid")
        user = self._user(user_id)
        target = self._user(target)
        if user["id"] == target["id"]:
            return {"status": 200}
        existing = self.repo.latest_edge(user["id"], target["id"])
        if existing is not None:
            if existing["action"] == action:
                return {"status": 200}
        elif action == "unfollow":
            return {"status": 200}
        edge_id = self.repo.add_edge(
            dict(user_id=user["id"], follower_id=target["id"], round=tid, action=action)
        )
        return {"status": 200, "follow_id": edge_id}

    def check_follow_relationship(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/check_follow_relationship``: is the latest edge for this ordered pair an active follow."""
        follower_id = require_id(require_key(data, "follower_id"), "follower_id")
        user_id = require_id(require_key(data, "user_id"), "user_id")
        latest = self.repo.latest_edge(user_id, follower_id)
        is_following = bool(latest and str(latest["action"] or "").strip().lower() == "follow")
        return {"status": 200, "is_following": is_following}

    def followers(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """``/followers``: rows whose ``user_id`` is the user (see the module note on the stored direction)."""
        user = self._user(require_key(data, "user_id"))
        return [
            {"user_id": edge["follower_id"], "username": user["username"], "since": edge["round"]}
            for edge in self.repo.list_edges(user["id"])
        ]
