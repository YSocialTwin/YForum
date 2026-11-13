"""Opinion, stress/reward and churn actions of the agents (F8): ``SET_OPINIONS``, ``STRESS_VARIATION`` and ``CHURN``.

They are what the reference agent does with ``/set_user_opinions``, ``/set_stress_reward_variations`` and ``/churn``
(its own churn, ``left_on`` the current round): the generator collects them as the other writes and the server writes
them in the round of the batch (the only writer is ``apply_actions``, Q-16).
"""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class SetOpinionsProcessor(BaseActionProcessor):
    action_type = "SET_OPINIONS"

    def validate(self, action) -> bool:
        return isinstance(action.payload.get("opinions"), dict) and bool(action.payload["opinions"])

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.opinion_service.set_user_opinions(
                {
                    "user_id": action.agent_id,
                    "round": context.current_round_id,
                    "opinions": payload["opinions"],
                    "id_interacted_with": payload.get("id_interacted_with", "-1"),
                    "id_post": payload.get("id_post", "-1"),
                    "stubborn_topics": payload.get("stubborn_topics"),
                }
            ),
        )


class StressVariationProcessor(BaseActionProcessor):
    action_type = "STRESS_VARIATION"

    def validate(self, action) -> bool:
        return bool(action.payload.get("user_id")) and bool(action.payload.get("variations"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.stress_reward_service.set_stress_reward_variations(
                {
                    "user_id": payload["user_id"],
                    "tid": context.current_round_id,
                    "variations": payload["variations"],
                    "action": payload.get("action"),
                }
            ),
        )


class ChurnProcessor(BaseActionProcessor):
    action_type = "CHURN"

    def process(self, action, context: ActionContext) -> ActionResult:
        return self.run(
            action,
            context,
            lambda: self.services.interest_service.churn_agents(
                {"user_id": action.agent_id, "left_on": context.current_round_id}
            ),
        )


MEMORY_METHODS = {
    "memory/reset": "reset",
    "memory/event": "event",
    "memory/social/upsert": "social_upsert",
    "memory/thread/upsert": "thread_upsert",
    "memory/community/update": "community_update",
    "memory/item/upsert": "item_upsert",
}


class MemoryWriteProcessor(BaseActionProcessor):
    """``MEMORY_WRITE``: one of the memory write routes of the reference agent (F9), applied in the batch."""

    action_type = "MEMORY_WRITE"

    def validate(self, action) -> bool:
        return action.payload.get("route") in MEMORY_METHODS and isinstance(
            action.payload.get("body"), dict
        )

    def process(self, action, context: ActionContext) -> ActionResult:
        method = MEMORY_METHODS[action.payload["route"]]
        return self.run(
            action,
            context,
            lambda: getattr(self.services.memory_service, method)(action.payload["body"]),
        )


class DecisionLogProcessor(BaseActionProcessor):
    """``DECISION_LOG``: a line of ``/log/agent_decision`` (F9)."""

    action_type = "DECISION_LOG"

    def process(self, action, context: ActionContext) -> ActionResult:
        return self.run(
            action,
            context,
            lambda: self.services.decision_log_service.log_agent_decision(
                action.payload.get("body")
            ),
        )
