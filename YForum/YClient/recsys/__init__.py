"""Recommender descriptors of the client and how they are assigned to an experiment and to its agents.

``set_recsys`` exists at two levels, as in the reference client: an *experiment* holds the recommenders every new agent
starts from (``ExperimentRecsys.set_recsys``), and each *agent* keeps its own copy (``AgentRecsys.set_rec_sys``), because
the descriptor stores the user it asks for. An agent that already has a recommender keeps it (an agent created with its own
``rec_sys`` is not overwritten by the experiment's).
"""

import copy
from typing import Any, Dict, List, Optional

from YForum.YClient.recsys.content import CONTENT_RECSYS, ContentRecSys
from YForum.YClient.recsys.follow import FOLLOW_RECSYS, FollowRecSys

__all__ = [
    "AgentRecsys",
    "CONTENT_RECSYS",
    "ContentRecSys",
    "ExperimentRecsys",
    "FOLLOW_RECSYS",
    "FollowRecSys",
    "build_content_recsys",
    "build_follow_recsys",
]


def build_content_recsys(name: str, **parameters: Any) -> ContentRecSys:
    """The content recommender called ``name`` (``ValueError`` for an unknown name)."""
    if name not in CONTENT_RECSYS:
        raise ValueError(f"unknown content recommender {name!r}; one of {sorted(CONTENT_RECSYS)}")
    return CONTENT_RECSYS[name](**parameters)


def build_follow_recsys(name: str, **parameters: Any) -> FollowRecSys:
    """The follow recommender called ``name`` (``ValueError`` for an unknown name)."""
    if name not in FOLLOW_RECSYS:
        raise ValueError(f"unknown follow recommender {name!r}; one of {sorted(FOLLOW_RECSYS)}")
    return FOLLOW_RECSYS[name](**parameters)


class AgentRecsys:
    """The recommenders of one agent. ``updates`` collects the ``update_user`` payloads the server must receive."""

    def __init__(
        self,
        user_id: str,
        content: Optional[ContentRecSys] = None,
        follow: Optional[FollowRecSys] = None,
    ):
        self.user_id = user_id
        self.content_rec_sys: Optional[ContentRecSys] = None
        self.follow_rec_sys: Optional[FollowRecSys] = None
        self.updates: List[Dict[str, Any]] = []
        self.set_rec_sys(content, follow)

    def set_rec_sys(
        self, content: Optional[ContentRecSys], follow: Optional[FollowRecSys]
    ) -> Dict[str, int]:
        """Give the agent its own copy of each recommender it does not have yet."""
        if content is not None and self.content_rec_sys is None:
            self.content_rec_sys = copy.deepcopy(content)
            self.content_rec_sys.add_user_id(self.user_id)
            self.updates.append({"recsys_type": content.name})
        if follow is not None and self.follow_rec_sys is None:
            self.follow_rec_sys = copy.deepcopy(follow)
            self.follow_rec_sys.add_user_id(self.user_id)
            self.updates.append({"frecsys_type": follow.name})
        return {"status": 200}


class ExperimentRecsys:
    """The recommenders an experiment hands to its agents."""

    def __init__(
        self, content: Optional[ContentRecSys] = None, follow: Optional[FollowRecSys] = None
    ):
        self.content_recsys = content
        self.follow_recsys = follow

    def set_recsys(self, content: Optional[ContentRecSys], follow: Optional[FollowRecSys]) -> None:
        self.content_recsys = content
        self.follow_recsys = follow

    def agent(
        self,
        user_id: str,
        content: Optional[ContentRecSys] = None,
        follow: Optional[FollowRecSys] = None,
    ) -> AgentRecsys:
        """Recommenders of a new agent: its own ones first, the experiment's for what it lacks."""
        agent = AgentRecsys(user_id, content, follow)
        agent.set_rec_sys(self.content_recsys, self.follow_recsys)
        return agent
