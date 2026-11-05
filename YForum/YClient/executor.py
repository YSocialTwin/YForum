"""Carrying out the actions: the batch processor that sends them and the round executor that decides them."""

import logging
import random
from typing import Any, Dict, List, Optional, Sequence

from YForum.YClient import federation
from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.generators import ActionContext, ActionGeneratorFactory
from YForum.YClient.generators.llm import LLMGenerator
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

    def affect_gate(self, agent: ClientAgent, ctx: ActionContext, daily: bool = False) -> float:
        """The churn and the activity effect of stress/reward (F8), as the reference client applies them to an agent.

        ``0.0`` when the agent leaves the system or skips its turn; else the action multiplier (``1.0`` when the module
        is off, so nothing changes without it). ``daily`` is the check before the daily follow round, which
        also draws against the multiplier. Every draw uses the global ``random`` of the step, as the reference.
        """
        if not (
            self.llm
            and getattr(agent, "is_llm", False)
            and getattr(agent, "stress_reward_enabled", False)
        ):
            return 1.0
        gen = LLMGenerator(ctx)

        def check():
            try:
                if agent.evaluate_stress_reward_churn(ctx.clock):
                    return None
            except Exception:  # the reference ignores a failing evaluation
                pass
            if daily:
                try:
                    agent.refresh_stress_reward_state(ctx.clock, force=True)
                except Exception:
                    pass
            try:
                return agent.current_stress_reward_activity_effect(ctx.clock, force=not daily)
            except Exception:
                return {"action_multiplier": 1.0, "skip_probability": 0.0}

        effect, actions = gen.bound(agent, check)
        self.batch.send(actions)
        if effect is None:
            return 0.0
        skip = max(0.0, min(1.0, float(effect.get("skip_probability", 0.0) or 0.0)))
        multiplier = max(0.01, min(1.0, float(effect.get("action_multiplier", 1.0) or 1.0)))
        if daily:
            if (skip > 0.0 and random.random() < skip) or random.random() >= multiplier:
                return 0.0
            return multiplier
        if skip > 0.0 and random.random() < skip:
            return 0.0
        return multiplier

    def refresh_affect(self, agent: ClientAgent, ctx: ActionContext) -> None:
        """Before each action the reference refreshes the stress/reward state of the agent (F8)."""
        if not (
            self.llm
            and getattr(agent, "is_llm", False)
            and getattr(agent, "stress_reward_enabled", False)
        ):
            return
        LLMGenerator(ctx).bound(
            agent, lambda: agent.refresh_stress_reward_state(ctx.clock, force=True)
        )

    def agent_turn(self, agent: ClientAgent, ctx: ActionContext, heartbeat=None) -> None:
        """An active agent: ``round_actions`` steps, each preceded by the reply to a mention."""
        multiplier = self.affect_gate(agent, ctx)
        if multiplier <= 0.0:
            return
        steps = max(1, int(round(float(agent.round_actions) * multiplier)))
        steps = federation.scale_actions(
            steps, agent.user_id
        )  # attention of the federation (F11); same steps without it
        for _ in range(steps):
            if heartbeat:
                heartbeat()
            self.refresh_affect(agent, ctx)
            candidates = self.scheduler.candidates(ctx.rng)
            factory = ActionGeneratorFactory(ctx, llm=self.llm)
            reply = factory.get_generator("reply").generate(agent)
            self.batch.send(reply.actions)
            self.step(agent, candidates, ctx)
        if hasattr(agent, "reset_round_post_count"):
            # the reference resets the post counter and the temperature when the agent's round is complete
            agent.reset_round_post_count()
