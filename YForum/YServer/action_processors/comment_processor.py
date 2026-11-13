# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/comment_processor.py (commit 2fc1721).
# Changes: the comment is written by PostService (thread root, topics of the thread, client_action_id and dedupe_key as in the reference); the id of the comment and whether it was deduplicated are returned
"""Comment processor: an agent replies to a post or to another comment."""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class CommentProcessor(BaseActionProcessor):
    action_type = "COMMENT"

    def validate(self, action) -> bool:
        payload = action.payload
        return bool(payload.get("post_id") and (payload.get("content") or payload.get("text")))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        result = self.run(
            action,
            context,
            lambda: self.services.post_service.create_comment(
                {
                    "user_id": action.agent_id,
                    "post_id": payload.get("post_id"),
                    "text": payload.get("content") or payload.get("text"),
                    "tid": context.current_round_id,
                    "client_action_id": payload.get("client_action_id"),
                    "hashtags": payload.get("hashtags"),
                    "mentions": payload.get("mentions"),
                    "emotions": payload.get("emotions"),
                }
            ),
            "comment_id",
        )
        return result
