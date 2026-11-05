"""Carrying out the actions: the batch processor that sends them and the round executor that decides them."""

import logging
import random
from typing import Any, Dict, List, Optional, Sequence

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.generators import ActionContext, ActionGeneratorFactory
from YForum.YClient.link import ServerLink
from YForum.YClient.scheduler import AgentScheduler


class BatchProcessor:
    """Sends the actions of one step to the server in a single call and keeps the counts."""

    def __init__(self, link: ServerLink, client_id: str, logger: Optional[logging.Logger] = None):
        self.link = link
        self.client_id = client_id
        self.logger = logger or logging.getLogger(__name__)
        self.sent = 0
        self.rejected = 0
        self.by_type: Dict[str, int] = {}

    def send(self, actions: Sequence[ActionDTO]) -> List[Any]:
        if not actions:
            return []
        results = self.link.call("apply_actions", self.client_id, list(actions))
        for action, result in zip(actions, results):
            if result.success:
                self.sent += 1
                self.by_type[action.action_type] = self.by_type.get(action.action_type, 0) + 1
            else:
                self.rejected += 1
                self.logger.debug(f"action {action.action_type} rejected: {result.error}")
        return results

    def finish_slot(self) -> None:
        """End the slot for this client (the barrier counts it as done)."""
        self.link.call("submit_actions", self.client_id, [])


class RoundExecutor:
    """The steps of the agents of one slot."""

    def __init__(
        self,
        link: ServerLink,
        scheduler: AgentScheduler,
        batch: BatchProcessor,
        reciprocal,
        max_length_thread_reading: int = 10,
        share_enabled: bool = False,
        client_id: str = "",
        llm: bool = False,
        num_slots: int = 24,
    ):
        self.link = link
        self.scheduler = scheduler
        self.batch = batch
        self.reciprocal = reciprocal
        self.max_length_thread_reading = max_length_thread_reading
        self.share_enabled = share_enabled
        self.client_id = client_id
        self.llm = llm
        self.num_slots = num_slots
        self.skipped: Dict[str, int] = {}

    def context(self, rng: random.Random, round_id: str, day: int, slot: int) -> ActionContext:
        return ActionContext(
            link=self.link,
            rng=rng,
            round_id=round_id,
            day=day,
            slot=slot,
            client_id=self.client_id,
            reciprocal=self.reciprocal,
            share_enabled=self.share_enabled,
            max_length_thread_reading=self.max_length_thread_reading,
            clock=day * self.num_slots + slot,
        )

    def step(self, agent: ClientAgent, candidates: Sequence[str], ctx: ActionContext) -> int:
        """One ``select_action``: choose one of the candidates, generate its actions and send them.

        A rule-based agent draws the action itself; a language-model agent hands the candidates to the model
        (``handler_action``), which picks one, and the matching method of the agent runs.
        """
        if self.llm and getattr(agent, "is_llm", False):
            generator = ActionGeneratorFactory(ctx, llm=True).get_generator("select_action")
            generator.candidates = list(candidates)
            if not generator.can_generate(agent):
                return 0
            result = generator.generate(agent)
            if result.skipped:
                self.skipped["select_action"] = self.skipped.get("select_action", 0) + 1
            self.batch.send(result.actions)
            return len(result.actions)
        action = self.scheduler.choose(candidates, ctx.rng)
        if action == "NONE":
            return 0
        factory = ActionGeneratorFactory(ctx)
        name = action.lower()
        if not factory.has_generator(name):
            return 0
        generator = factory.get_generator(name)
        if not generator.can_generate(agent):
            return 0
        result = generator.generate(agent)
        if result.skipped:
            self.skipped[name] = self.skipped.get(name, 0) + 1
        self.batch.send(result.actions)
        return len(result.actions)

    def agent_turn(self, agent: ClientAgent, ctx: ActionContext, heartbeat=None) -> None:
        """An active agent: ``round_actions`` steps, each preceded by the reply to a mention."""
        for _ in range(max(1, agent.round_actions)):
            if heartbeat:
                heartbeat()
            candidates = self.scheduler.candidates(ctx.rng)
            factory = ActionGeneratorFactory(ctx, llm=self.llm)
            reply = factory.get_generator("reply").generate(agent)
            self.batch.send(reply.actions)
            self.step(agent, candidates, ctx)
        if hasattr(agent, "reset_round_post_count"):
            # the reference resets the post counter and the temperature when the agent's round is complete
            agent.reset_round_post_count()
