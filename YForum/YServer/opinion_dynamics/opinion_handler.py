# Provenance: adapted from YSimulator YSimulator/YServer/opinion_dynamics/opinion_handler.py (commit 2fc1721).
# Changes: the handler works over the opinion repository of YForum (round numbers instead of an adapter, no Redis); the neighbours are the users the reference route /get_users_opinions reads (follower_id of the rows of user_id, Q-40); the models run on the client (OpinionManager); names YSimulator -> YForum
"""Opinion handler of the server: existence checks, the latest opinion of an agent and the opinions of its neighbours.

Opinions are never created in advance: the first one is written at the first interaction (or at the seeding of the
agent) by the client, so that the ``cold_start`` setting of the model decides its value.
"""

import logging
from typing import Any, Dict, List, Optional


class OpinionHandler:
    """What the server knows about opinions: latest values and the neighbours' opinions on a topic."""

    def __init__(self, repo, enabled: bool = True, logger: Optional[logging.Logger] = None):
        self.repo = repo
        self.enabled = enabled
        self.logger = logger or logging.getLogger(__name__)

    def latest_rows(self, agent_id: str, topic_id: str) -> List[Dict[str, Any]]:
        """The rows of the latest round of the agent on the topic (oldest write first)."""
        return self.repo.latest_opinion_rows(agent_id, topic_id)

    def get_latest_opinion(self, agent_id: str, topic_id: str) -> Optional[float]:
        rows = self.latest_rows(agent_id, topic_id)
        return rows[-1]["opinion"] if rows else None

    def ensure_agent_opinion_exists(self, agent_id: str, topic_id: str) -> bool:
        """True when the agent has an opinion on the topic; nothing is created (the client decides the first value)."""
        if not self.enabled:
            return False
        return self.get_latest_opinion(agent_id, topic_id) is not None

    def get_neighbors_opinions(self, agent_id: str, topic_id: str) -> List[float]:
        """Latest opinions on the topic of the users ``agent_id`` is linked to."""
        try:
            neighbours = self.repo.followees(agent_id)
            if not neighbours:
                return []
            return self.repo.latest_opinions_on(topic_id, neighbours)
        except Exception as exc:  # noqa: BLE001
            self.logger.error("error getting the opinions of the neighbours: %s", exc)
            return []
