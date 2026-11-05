"""The life of the population: registration, new agents, churn, the daily follow round and the roster file.

* ``register`` sends a batch of profiles to the server (``register_users``) and returns the agents that were accepted.
* ``add_agents`` makes new agents with the generator of the reference and registers them, retrying a name the server
  refuses (the names of agents of other clients are not known here).
* ``churn`` removes ``max(1, int(n_agents * percentage_removed_agents_iteration))`` agents through the server, which
  picks the ones that posted longest ago.
* ``save_agents`` and ``load_existing_agents`` are the restart pair of the reference (``YClientWeb``): the roster is
  written at the end of each day and read back on a restart, registering again (the server answers with the stored id).
"""

import inspect
import json
import logging
import random
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import AgentProfile
from YForum.YClient.link import ServerLink
from YForum.YClient.population import generate_profile, sample_extra_interests
from YForum.YClient.recsys import (
    AgentRecsys,
    build_content_recsys,
    build_follow_recsys,
)

DEFAULT_CONTENT = "ReverseChronoFollowersPopularity"
DEFAULT_FOLLOW = "PreferentialAttachment"


def _build(builder, name: str, **parameters: Any):
    """Build a recommender passing only the parameters its constructor has."""
    from YForum.YClient.recsys import CONTENT_RECSYS, FOLLOW_RECSYS

    registry = CONTENT_RECSYS if builder is build_content_recsys else FOLLOW_RECSYS
    if name not in registry:
        raise ValueError(f"unknown recommender {name!r}; one of {sorted(registry)}")
    accepted = inspect.signature(registry[name].__init__).parameters
    return builder(name, **{k: v for k, v in parameters.items() if k in accepted})


class LifecycleManager:
    """Registration and removal of agents."""

    def __init__(
        self,
        link: ServerLink,
        config: Dict[str, Any],
        logger: Optional[logging.Logger] = None,
        owner: str = "admin",
    ):
        self.link = link
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.owner = owner
        # builds the agent of a registered profile (the simulator sets it for language-model agents)
        self.agent_factory: Optional[Callable[[AgentProfile, AgentRecsys], ClientAgent]] = None
        agents = config.get("agents", {})
        recsys = config.get("recsys", {})
        self.content_name = recsys.get("content", DEFAULT_CONTENT)
        self.follow_name = recsys.get("follow", DEFAULT_FOLLOW)
        self.content_parameters = {
            "n_posts": recsys.get("n_posts", 10),
            "followers_ratio": (
                recsys["followers_ratio"]
                if recsys.get("followers_ratio") is not None
                else agents.get("reading_from_follower_ratio", 0.6)
            ),
            "visibility_rounds": config.get("posts", {}).get("visibility_rounds", 36),
        }
        self.follow_parameters = {
            "n_neighbors": recsys.get("n_neighbors", 10),
            "leaning_bias": recsys.get("leaning_bias", 1.5),
        }
        sim = config.get("simulation", {})
        self.percentage_new = float(sim.get("percentage_new_agents_iteration", 0) or 0)
        self.percentage_removed = float(sim.get("percentage_removed_agents_iteration", 0) or 0)

    # ---- registration -------------------------------------------------------------------------------------------

    def _recsys_for(self, profile: AgentProfile):
        content = _build(
            build_content_recsys, profile.rec_sys or self.content_name, **self.content_parameters
        )
        follow = _build(
            build_follow_recsys, profile.frec_sys or self.follow_name, **self.follow_parameters
        )
        return content, follow

    def register(
        self,
        profiles: Sequence[AgentProfile],
        round_id: str,
        extra_interests: Optional[Dict[str, List[str]]] = None,
    ) -> Tuple[List[ClientAgent], List[AgentProfile]]:
        """Register the profiles; returns ``(agents accepted, profiles refused)``."""
        if not profiles:
            return [], []
        items, recsys = [], []
        for profile in profiles:
            content, follow = self._recsys_for(profile)
            profile.joined_on = round_id or "-1"
            item = profile.register_payload()
            interests = list(profile.interests) + list(
                (extra_interests or {}).get(profile.name, [])
            )
            if interests and round_id:
                item["interests"] = interests
                item["round"] = round_id
            item["recsys_type"] = content.name
            item["frecsys_type"] = follow.name
            items.append(item)
            recsys.append((content, follow))
        answers = self.link.call("register_users", items)
        agents, refused = [], []
        for profile, answer, (content, follow) in zip(profiles, answers, recsys):
            user_id = answer.get("id") if isinstance(answer, dict) else None
            if answer.get("status") != 200 or not user_id:
                refused.append(profile)
                continue
            profile.user_id = str(user_id)
            profile.rec_sys, profile.frec_sys = content.name, follow.name
            recsys_of_agent = AgentRecsys(profile.user_id, content, follow)
            if self.agent_factory is not None:
                agent = self.agent_factory(profile, recsys_of_agent)
            else:
                agent = ClientAgent(profile, recsys_of_agent)
            agents.append(agent.configure(self.config.get("agents", {})))
        return agents, refused

    def add_agents(
        self, count: int, round_id: str, rng: random.Random, used_names: Set[str]
    ) -> List[ClientAgent]:
        """``count`` new generated agents (each tried up to 8 times, as the reference does)."""
        created: List[ClientAgent] = []
        pending = count
        attempts = 0
        while pending > 0 and attempts < 8:
            attempts += 1
            profiles = [
                generate_profile(self.config, rng, self.owner, used_names) for _ in range(pending)
            ]
            extra = {p.name: sample_extra_interests(self.config, rng) for p in profiles}
            accepted, refused = self.register(profiles, round_id, extra)
            created += accepted
            pending = len(refused)
            used_names.update(p.name for p in refused)
        if pending:
            self.logger.warning(f"{pending} new agents could not be registered")
        return created

    # ---- churn --------------------------------------------------------------------------------------------------

    def churn(self, roster: List[ClientAgent], round_id: str) -> List[ClientAgent]:
        """Ask the server to remove the agents that left; returns the roster without them."""
        if self.percentage_removed <= 0 or not roster:
            return roster
        n_users = max(1, int(len(roster) * self.percentage_removed))
        answer = self.link.call("churn_agents", {"n_users": n_users, "left_on": round_id})
        removed = {str(i) for i in (answer.get("removed") or {})}
        for agent in roster:
            if agent.user_id in removed:
                agent.left_on = round_id
        return [a for a in roster if a.user_id not in removed]

    # ---- the roster file ----------------------------------------------------------------------------------------

    @staticmethod
    def save_agents(path: Path, roster: Sequence[ClientAgent]) -> None:
        """Write the agents that are in the system (the file ``load_existing_agents`` reads)."""
        payload = {"agents": [a.profile.as_dict() for a in roster if a.left_on is None]}
        tmp = Path(str(path) + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)

    def load_existing_agents(self, path: Path, round_id: str) -> List[ClientAgent]:
        """The agents of a saved roster, registered again (an existing user answers with its stored id)."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        profiles = []
        for entry in data.get("agents", []):
            known = {k: v for k, v in entry.items() if k in AgentProfile.__dataclass_fields__}
            profiles.append(AgentProfile(**known))
        agents, refused = [], []
        for start in range(0, len(profiles), 500):
            batch = profiles[start : start + 500]
            ok, bad = self.register(batch, round_id)
            agents += ok
            refused += bad
        if refused:
            self.logger.warning(f"{len(refused)} saved agents could not be loaded")
        return agents
