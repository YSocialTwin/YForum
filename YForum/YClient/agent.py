"""The agent of the client: a profile, its recommenders and the follow rules of the reference rule-based agent.

The reference (``FakeAgent``) keeps three probabilities as class attributes with the value 0.0, so an agent built by
any path has them. They stay 0.0 unless the configuration sets them (``agents.probability_of_daily_follow``,
``probability_of_secondary_follow`` and ``probability_of_follow_back``).
"""

import random
from typing import Any, Dict, List, Optional

from YForum.YClient.classes.ray_models import AgentProfile
from YForum.YClient.recsys import AgentRecsys


class ClientAgent:
    """One simulated user, as the client sees it."""

    probability_of_daily_follow = 0.0
    probability_of_secondary_follow = 0.0
    probability_of_follow_back = 0.0

    def __init__(self, profile: AgentProfile, recsys: Optional[AgentRecsys] = None):
        self.profile = profile
        self.recsys = recsys
        self.attention_window = 336
        self.left_on: Optional[str] = None
        self.simulation_client: Any = None

    # ---- profile shortcuts --------------------------------------------------------------------------------------

    @property
    def user_id(self) -> str:
        return self.profile.user_id

    @property
    def name(self) -> str:
        return self.profile.name

    @property
    def round_actions(self) -> int:
        return int(self.profile.round_actions)

    @property
    def content_rec_sys(self):
        return self.recsys.content_rec_sys if self.recsys else None

    @property
    def follow_rec_sys(self):
        return self.recsys.follow_rec_sys if self.recsys else None

    def configure(self, agents_config: Dict[str, Any]) -> "ClientAgent":
        """Read the per-agent parameters from the ``agents`` section of the configuration."""
        self.attention_window = int(agents_config.get("attention_window", 336))
        self.probability_of_daily_follow = float(
            agents_config.get("probability_of_daily_follow", 0) or 0
        )
        self.probability_of_secondary_follow = float(
            agents_config.get("probability_of_secondary_follow", 0) or 0
        )
        self.probability_of_follow_back = float(
            agents_config.get("probability_of_follow_back", 0) or 0
        )
        return self

    # ---- follow rules -------------------------------------------------------------------------------------------

    def should_reciprocate_follow_event(self, rng: random.Random) -> bool:
        """The reference draws ``rand() <= p`` and never reciprocates when ``p`` is 0."""
        if self.probability_of_follow_back <= 0:
            return False
        return bool(rng.random() <= self.probability_of_follow_back)

    def handle_reciprocal_follow_event(
        self, source: "ClientAgent", action: str, round_id: str, link, rng: random.Random
    ) -> List[Dict[str, Any]]:
        """The follow or unfollow this agent answers with when ``source`` has just followed or unfollowed it.

        Returns the payloads of the actions to send (empty when the agent does not reciprocate): a follow back only
        when the reverse edge does not exist, an unfollow back only when it does, and only with probability
        ``probability_of_follow_back``.
        """
        if source is None or not source.user_id or source.user_id == self.user_id:
            return []
        action = str(action or "").strip().lower()
        reverse = self.follows(link, source.user_id)
        if action == "follow" and reverse:
            return []
        if action == "unfollow" and not reverse:
            return []
        if not self.should_reciprocate_follow_event(rng):
            return []
        return [{"agent": self, "target": source.user_id, "action": action}]

    def follows(self, link, user_id: str) -> bool:
        """Is this agent following ``user_id`` now (the server's ``check_follow_relationship``)."""
        answer = link.call(
            "check_follow_relationship", {"follower_id": user_id, "user_id": self.user_id}
        )
        return bool(answer.get("is_following"))
