"""Interest and vote actions of the agents (F5, Q-29): ``SET_INTERESTS`` and ``CAST``.

``SET_INTERESTS`` is what the reference client does with ``/set_user_interests`` after an action: the payload names a
``post_id`` (the topics of that post, or of its thread root) or ``topics`` (ids or names). ``CAST`` is ``/cast_preference``.
"""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class SetInterestsProcessor(BaseActionProcessor):
    action_type = "SET_INTERESTS"

    def validate(self, action) -> bool:
        return bool(action.payload.get("post_id") or action.payload.get("topics"))

    def process(self, action, context: ActionContext) -> ActionResult:
        service = self.services.interest_service

        def call():
            if action.payload.get("post_id"):
                service.record_post_interests(
                    action.agent_id, action.payload["post_id"], context.current_round_id
                )
                return {"status": 200}
            return service.set_user_interests(
                {
                    "user_id": action.agent_id,
                    "interests": list(action.payload["topics"]),
                    "round": context.current_round_id,
                }
            )

        return self.run(action, context, call)


class CastProcessor(BaseActionProcessor):
    action_type = "CAST"

    def validate(self, action) -> bool:
        return bool(action.payload.get("post_id") and action.payload.get("vote"))

    def process(self, action, context: ActionContext) -> ActionResult:
        return self.run(
            action,
            context,
            lambda: self.services.interest_service.cast_preference(
                {
                    "user_id": action.agent_id,
                    "vote": action.payload["vote"],
                    "content_type": action.payload.get("content_type", "Post"),
                    "content_id": action.payload["post_id"],
                    "tid": context.current_round_id,
                }
            ),
        )
