# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/action_router.py (commit 2fc1721).
# Changes: F10: NEWS, IMAGE_POST, COMMENT_IMAGE and SHARE; F9: MEMORY_WRITE and DECISION_LOG; F8: SET_OPINIONS, STRESS_VARIATION and CHURN; F5: SET_INTERESTS and CAST; processors of the forum (POST, COMMENT, reactions, FOLLOW, UNFOLLOW, REPORT); an action type without a processor is rejected instead of being treated as a reaction; a plain dict is accepted as an action; names YSimulator -> YForum
"""Action router: dispatches each action to the processor of its type (Strategy pattern)."""

import logging
from typing import Any, Dict, Optional

from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YServer.action_processors.affect_processor import (
    ChurnProcessor,
    DecisionLogProcessor,
    MemoryWriteProcessor,
    SetOpinionsProcessor,
    StressVariationProcessor,
)
from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)
from YForum.YServer.action_processors.comment_processor import CommentProcessor
from YForum.YServer.action_processors.community_processor import (
    CreateTopicProcessor,
    CrosspostProcessor,
)
from YForum.YServer.action_processors.follow_processor import FollowProcessor
from YForum.YServer.action_processors.interest_processor import (
    CastProcessor,
    SetInterestsProcessor,
)
from YForum.YServer.action_processors.news_processor import (
    CommentImageProcessor,
    ImagePostProcessor,
    NewsProcessor,
    ShareProcessor,
)
from YForum.YServer.action_processors.post_processor import PostProcessor
from YForum.YServer.action_processors.reaction_processor import REACTION_TYPES, ReactionProcessor
from YForum.YServer.action_processors.report_processor import ReportProcessor
from YForum.YServer.action_processors.unfollow_processor import UnfollowProcessor


def as_action(action: Any) -> ActionDTO:
    """An ``ActionDTO`` from the object a client sent (a dataclass, or a dict with the same fields)."""
    if isinstance(action, ActionDTO):
        return action
    if isinstance(action, dict):
        return ActionDTO(
            agent_id=str(action.get("agent_id") or ""),
            action_type=str(action.get("action_type") or ""),
            payload=dict(action.get("payload") or {}),
        )
    raise TypeError(f"not an action: {type(action).__name__}")


class ActionRouter:
    """Registry of the processors; ``route`` validates and processes one action."""

    def __init__(self, services: Any, logger: Optional[logging.Logger] = None):
        self.services = services
        self.logger = logger or logging.getLogger(__name__)
        reaction = ReactionProcessor(services, logger)
        self.processors: Dict[str, BaseActionProcessor] = {
            "POST": PostProcessor(services, logger),
            "COMMENT": CommentProcessor(services, logger),
            "FOLLOW": FollowProcessor(services, logger),
            "UNFOLLOW": UnfollowProcessor(services, logger),
            "SET_INTERESTS": SetInterestsProcessor(services, logger),
            "CAST": CastProcessor(services, logger),
            "CREATE_TOPIC": CreateTopicProcessor(services, logger),
            "CROSSPOST": CrosspostProcessor(services, logger),
            "SET_OPINIONS": SetOpinionsProcessor(services, logger),
            "STRESS_VARIATION": StressVariationProcessor(services, logger),
            "MEMORY_WRITE": MemoryWriteProcessor(services, logger),
            "DECISION_LOG": DecisionLogProcessor(services, logger),
            "CHURN": ChurnProcessor(services, logger),
            "NEWS": NewsProcessor(services, logger),
            "IMAGE_POST": ImagePostProcessor(services, logger),
            "COMMENT_IMAGE": CommentImageProcessor(services, logger),
            "SHARE": ShareProcessor(services, logger),
            "REPORT": ReportProcessor(services, logger),
            "REPORT_TOXIC": ReportProcessor(services, logger),
            "REPORT_OFFENSIVE": ReportProcessor(services, logger),
            **{name: reaction for name in REACTION_TYPES},
        }

    def route(self, action: Any, context: ActionContext) -> ActionResult:
        try:
            action = as_action(action)
        except TypeError as exc:
            return ActionResult(success=False, action_type="", agent_id="", error=str(exc))
        processor = self.processors.get(action.action_type)
        if processor is None:
            self.logger.warning(f"No processor for action type {action.action_type!r}")
            return ActionResult(
                success=False,
                action_type=action.action_type,
                agent_id=action.agent_id,
                error=f"unsupported action type {action.action_type!r}",
            )
        if not processor.validate(action):
            self.logger.warning(f"Action validation failed for {action.action_type}")
            return ActionResult(
                success=False,
                action_type=action.action_type,
                agent_id=action.agent_id,
                error="Action validation failed",
            )
        return processor.process(action, context)

    def register_processor(self, action_type: str, processor: BaseActionProcessor) -> None:
        """Add or replace the processor of an action type (later phases register theirs)."""
        self.processors[action_type] = processor
        self.logger.info(f"Registered processor for action type: {action_type}")
