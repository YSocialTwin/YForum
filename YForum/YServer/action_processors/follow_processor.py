# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/follow_processor.py (commit 2fc1721).
# Changes: the edge is written by FollowService with the storage of the reference (follow.user_id follows follow.follower_id); the target is read from the payload; the id of the edge is returned
"""Follow processor: an agent starts following another account."""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class FollowProcessor(BaseActionProcessor):
    action_type = "FOLLOW"
    follow_action = "follow"

    def validate(self, action) -> bool:
        return bool(action.payload.get("target"))

    def process(self, action, context: ActionContext) -> ActionResult:
        return self.run(
            action,
            context,
            lambda: self.services.follow_service.add_follow(
                {
                    "user_id": action.agent_id,
                    "target": action.payload.get("target"),
                    "action": self.follow_action,
                    "tid": context.current_round_id,
                }
            ),
            "follow_id",
        )
