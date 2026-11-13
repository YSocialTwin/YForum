"""Framework of the action generators: one generator per action of the forum.

A generator turns the decision "this agent performs action X now" into the list of ``ActionDTO`` the server has to
carry out (the reference agent makes one or more HTTP calls for it). It may read from the server through the link, but
it never writes: writes are returned, and the round executor sends them. The shape (a context, ``generate`` and a
factory with a registry by action name) follows the generators of YSimulator, without the language-model parts.
"""

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.link import ServerLink


@dataclass
class ActionContext:
    """What a generator needs: the server, the random source and the state of the slot."""

    link: ServerLink
    rng: random.Random
    round_id: str
    day: int = 0
    slot: int = 0
    client_id: str = ""
    # called as reciprocal(actor, target_id, action) -> [ {"agent", "target", "action"} ] (follow back, F5)
    reciprocal: Optional[Callable[[ClientAgent, str, str], List[Dict[str, Any]]]] = None
    share_enabled: bool = False
    max_length_thread_reading: int = 10
    # whole slots since the start (the reference's integer round id, for the reply cooldown and the like)
    clock: int = 0


@dataclass
class GeneratorResult:
    """Actions to send, in order; ``skipped`` says why nothing was produced (for the log and the tests)."""

    actions: List[ActionDTO] = field(default_factory=list)
    skipped: str = ""


class BaseGenerator(ABC):
    """An action generator."""

    action = ""

    def __init__(self, context: ActionContext):
        self.context = context

    @abstractmethod
    def generate(self, agent: ClientAgent) -> GeneratorResult:
        """The actions of ``agent`` for this action."""

    def can_generate(self, agent: ClientAgent) -> bool:
        return agent.user_id != "" and agent.left_on is None

    # ---- shared helpers -----------------------------------------------------------------------------------------

    def dto(self, agent: ClientAgent, action_type: str, **payload: Any) -> ActionDTO:
        return ActionDTO(agent_id=agent.user_id, action_type=action_type, payload=payload)
