# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/base_processor.py (commit 2fc1721).
# Changes: ActionResult carries the ids created by the action in ``new_ids`` and ``metadata`` (D-1: the client cannot guess them); the processors take the service container of YForum (``service_factory.Services``); names YSimulator -> YForum
"""Base classes of the action processing framework (Strategy pattern, one processor per action type)."""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from YForum.YServer.services.errors import InvalidRequest


@dataclass
class ActionContext:
    """What a processor needs to know about the simulation: the round that is being played."""

    current_round_id: str
    day: int
    slot: int


@dataclass
class ActionResult:
    """Outcome of an action: success, ids created (returned to the client), error and extra data."""

    success: bool
    action_type: str
    agent_id: str
    new_ids: List[str] = field(default_factory=list)
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseActionProcessor(ABC):
    """An action type (POST, COMMENT, FOLLOW, ...) and the service call that carries it out."""

    action_type = ""

    def __init__(self, services: Any, logger: Optional[logging.Logger] = None):
        self.services = services
        self.logger = logger or logging.getLogger(__name__)

    @abstractmethod
    def process(self, action: Any, context: ActionContext) -> ActionResult:
        """Carry out one action (``ActionDTO``) in the round of ``context``."""

    def validate(self, action: Any) -> bool:
        """Cheap check before processing; the services validate the content."""
        return True

    def failure(self, action: Any, error: str) -> ActionResult:
        return ActionResult(
            success=False,
            action_type=action.action_type,
            agent_id=action.agent_id,
            error=error,
        )

    def run(self, action: Any, context: ActionContext, call, *id_keys: str) -> ActionResult:
        """Call a service and turn its answer or its ``InvalidRequest`` into an ``ActionResult``.

        ``id_keys`` name the keys of the answer that hold an id created by the action; they become ``new_ids`` and
        ``metadata``. An answer whose ``status`` is not 200 (the reference reports some failures that way) is a
        failed action.
        """
        try:
            answer = call()
        except InvalidRequest as exc:
            self.logger.warning(f"{action.action_type} refused: {exc}")
            return self.failure(action, str(exc))
        except Exception as exc:  # a processor never takes the server down
            self.logger.error(f"Error processing {action.action_type}: {exc}")
            return self.failure(action, str(exc))
        if isinstance(answer, dict) and answer.get("status", 200) != 200:
            return self.failure(action, str(answer.get("error") or answer.get("status")))
        answer = answer if isinstance(answer, dict) else {}
        found = {key: answer[key] for key in id_keys if answer.get(key)}
        return ActionResult(
            success=True,
            action_type=action.action_type,
            agent_id=action.agent_id,
            new_ids=list(found.values()),
            metadata=found,
        )
