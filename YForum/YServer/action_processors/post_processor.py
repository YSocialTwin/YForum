# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/post_processor.py (commit 2fc1721).
# Changes: the post is written by PostService (hashtags, mentions, emotions and topic ids arrive in the payload as in the reference client; the article, image and opinion handling of YSimulator arrives with F8 and F10); the id of the post is returned
"""Post processor: an agent publishes a post (a new thread of the forum)."""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class PostProcessor(BaseActionProcessor):
    action_type = "POST"

    def validate(self, action) -> bool:
        return bool(action.payload.get("content") or action.payload.get("tweet"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        topics = list(payload.get("topics") or [])
        if payload.get("topic") and payload["topic"] not in topics:
            topics.append(payload["topic"])
        body = {
            "user_id": action.agent_id,
            "tweet": payload.get("content") or payload.get("tweet"),
            "tid": context.current_round_id,
            "topics": topics,
            "hashtags": payload.get("hashtags"),
            "mentions": payload.get("mentions"),
            "emotions": payload.get("emotions"),
        }
        for key in (
            "crosspost",
            "crosspost_to",
        ):  # federation (F11): where the author wants the post to be seen too
            if key in payload:
                body[key] = payload[key]
        return self.run(
            action,
            context,
            lambda: self.services.post_service.create_post(body),
            "post_id",
        )
