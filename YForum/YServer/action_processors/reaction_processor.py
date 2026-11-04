# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/reaction_processor.py (commit 2fc1721).
# Changes: the reaction is carried out by ReactionService (no database adapter in the processor); the type is the lower-case word the reference stores (like, dislike, ...); the id of the reaction is returned in the result
"""Reaction processor: LIKE, DISLIKE and the other reactions (LOVE, LAUGH, ANGRY, SAD) to a post or comment."""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)

REACTION_TYPES = ("LIKE", "DISLIKE", "LOVE", "LAUGH", "ANGRY", "SAD")


class ReactionProcessor(BaseActionProcessor):
    action_type = "REACTION"

    def validate(self, action) -> bool:
        return bool(action.payload.get("post_id"))

    def process(self, action, context: ActionContext) -> ActionResult:
        return self.run(
            action,
            context,
            lambda: self.services.reaction_service.add_reaction(
                {
                    "user_id": action.agent_id,
                    "post_id": action.payload.get("post_id"),
                    "type": action.action_type.lower(),
                    "tid": context.current_round_id,
                }
            ),
            "reaction_id",
        )
