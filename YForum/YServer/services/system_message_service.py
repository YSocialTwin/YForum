"""System message service: the messages of the moderation layer that are active for a user in a round.

Route ``/get_active_system_messages`` of YServerReddit. A message is active in round ``r`` when ``r`` is not before its
``from_round`` and, if it has a ``duration``, not after ``from_round + duration``. Rounds are compared by their number
(``rounds.seq``, Q-20), never by identifier. The round is the ``tid`` of the request, or the latest round when it is
missing; a ``tid`` that cannot be placed makes every message inactive (the reference does the same for a ``tid`` that is
not a number).
"""

from typing import Any, Dict, List, Optional

from YForum.YServer.services.common import is_id
from YForum.YServer.services.errors import InvalidRequest


class SystemMessageService:
    def __init__(self, services):
        self.repo = services.system_message_repo

    @staticmethod
    def _active(message: Dict[str, Any], current: Optional[int], placeable: bool) -> bool:
        if current is None and placeable:
            return True  # no round to compare with: everything addressed to the user is active
        if not placeable:
            return False
        start = message["from_round_seq"]
        if message["from_round"] is not None and start is None:
            return False
        if start is not None and current < start:
            return False
        if (
            start is not None
            and message["duration"] is not None
            and current > start + int(message["duration"])
        ):
            return False
        return True

    def get_active_system_messages(self, data: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """``/get_active_system_messages``: the active messages of ``user_id``, as the reference lists them."""
        if not isinstance(data, dict):
            raise InvalidRequest("a JSON object is required", 500)
        user_id = data.get("user_id")
        if user_id is None:
            return []
        if not is_id(user_id):
            raise InvalidRequest("user_id must be an identifier", 500)
        tid = data.get("tid")
        if tid is None:
            current, placeable = self.repo.latest_round_seq(), True
        else:
            current = self.repo.resolve_round_seq(tid)
            placeable = current is not None
        return [
            {
                key: message[key]
                for key in ("id", "type", "message", "to_uid", "from_round", "duration")
            }
            for message in self.repo.get_system_messages(user_id)
            if self._active(message, current, placeable)
        ]
