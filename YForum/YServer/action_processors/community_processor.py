"""Community actions of the agents (opt-in): ``CREATE_TOPIC`` founds a thematic community, ``CROSSPOST`` shows the
agent's last original post of the round in another community.

Both are batched like the other writes. The id of a founded topic is derived from its name by the client, so the
``POST`` that follows can name it; ``CROSSPOST`` finds the post through the author and the round.
"""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class CreateTopicProcessor(BaseActionProcessor):
    action_type = "CREATE_TOPIC"

    def validate(self, action) -> bool:
        return bool(action.payload.get("name"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.interest_service.create_topic(
                {
                    "user_id": action.agent_id,
                    "name": payload.get("name"),
                    "topic_id": payload.get("topic_id"),
                    "max_topics": payload.get("max_topics"),
                    "tid": context.current_round_id,
                }
            ),
            "id",
        )


class CrosspostProcessor(BaseActionProcessor):
    action_type = "CROSSPOST"

    def validate(self, action) -> bool:
        return bool(action.payload.get("topic_id"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.interest_service.crosspost_thread(
                {
                    "user_id": action.agent_id,
                    "post_id": payload.get("post_id"),
                    "topic_id": payload.get("topic_id"),
                    "text": payload.get("text"),
                    "tid": context.current_round_id,
                }
            ),
            "id",
        )
