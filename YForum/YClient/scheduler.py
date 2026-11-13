"""Who acts in a slot and what each agent does: the scheduling rules of the reference client.

* In slot ``h`` (0-23) ``max(int(n_agents * hourly_activity[h]), 1)`` agents are active, sampled without replacement
  from the agents that are in the system and shuffled.
* An active agent runs ``round_actions`` steps. In each step two actions are drawn with replacement from the actions
  with a positive likelihood (weighted), ``NONE`` is added, and one of the three is chosen at random.
* The likelihoods are normalised; ``SHARE`` counts only when the experiment opens it (``simulation.share_enabled``),
  as the reference does through the federation switch; ``NEWS`` is read as ``SHARE_LINK``.
* ``daily_actions``, ``activity_profile`` and ``daily_activity_level`` are stored with the agent but not used by the
  reference to schedule anything, and they are not used here either. There are no archetypes in the reference.
"""

import random
from typing import Dict, List, Sequence

from YForum.YClient.agent import ClientAgent


def normalise_likelihood(raw: Dict[str, float], share_enabled: bool = False) -> Dict[str, float]:
    """Upper-case keys, ``SHARE`` off unless enabled, weights summing to 1 (``{"NONE": 1}`` when all are zero)."""
    likelihood = {str(a).upper(): float(v) for a, v in (raw or {}).items()}
    if "SHARE" in likelihood and not share_enabled:
        likelihood["SHARE"] = 0.0
    total = sum(likelihood.values())
    if total <= 0:
        return {"NONE": 1.0}
    return {a: v / total for a, v in likelihood.items()}


class AgentScheduler:
    """Slot sampling and action choice."""

    def __init__(
        self,
        hourly_activity: Dict[str, float],
        actions_likelihood: Dict[str, float],
        share_enabled: bool = False,
    ):
        self.hourly_activity = {str(k): float(v) for k, v in hourly_activity.items()}
        self.actions_likelihood = normalise_likelihood(actions_likelihood, share_enabled)
        self.actions = [a for a, v in self.actions_likelihood.items() if v > 0]

    def expected_active(self, n_agents: int, hour: int) -> int:
        return max(int(n_agents * self.hourly_activity.get(str(hour), 0.0)), 1)

    def sample_active(
        self, agents: Sequence[ClientAgent], hour: int, rng: random.Random
    ) -> List[ClientAgent]:
        """The active agents of the slot, in the order they act."""
        pool = list(agents)
        if not pool:
            return []
        chosen = rng.sample(pool, min(self.expected_active(len(pool), hour), len(pool)))
        rng.shuffle(chosen)
        return chosen

    def candidates(self, rng: random.Random) -> List[str]:
        """Two weighted draws plus ``NONE``."""
        weights = [self.actions_likelihood[a] for a in self.actions]
        picked = rng.choices(self.actions, k=2, weights=weights)
        picked.append("NONE")
        return picked

    @staticmethod
    def choose(candidates: Sequence[str], rng: random.Random) -> str:
        """One candidate at random; ``NEWS`` means ``SHARE_LINK``."""
        action = rng.choice(list(candidates))
        return "SHARE_LINK" if action == "NEWS" else action
