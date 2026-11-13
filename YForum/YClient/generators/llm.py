"""Generators of the language-model agent: each runs the reference method of the agent and returns the actions it made.

The reference agent decides with a model (``select_action``: ``handler_action``) and then acts with the methods of the
agent (``post``, ``comment``, ``reaction``, ``report``, ``follow``, ``cast``, ``reply``). Those methods are copied
verbatim (``llm_agent/reference_methods.py``); what a generator adds is the frame of the batch architecture: it binds
the server link and the random stream of the step (``http_shim.bind``), runs the method and returns the writes it
collected (``ActionDTO``), which the round executor sends. A generator never writes to the server itself.

``LLMSelectActionGenerator`` is the one the executor uses (it is ``select_action``: the model picks among the candidate
actions and the matching method runs). The others run one action directly, for the pilot tools and the tests; their
branches are the ones of ``select_action`` (the reference lines are in ``tests/parity/llm-calls.md``).
"""

import json
from typing import Any, Callable, List, Optional

from YForum.YClient.agent import ClientAgent
from YForum.YClient.generators.base import BaseGenerator, GeneratorResult
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent.reference_methods import _pid


class LLMGenerator(BaseGenerator):
    """Binds the link and the random stream, runs one call of the agent and collects its writes."""

    def can_generate(self, agent: ClientAgent) -> bool:
        return getattr(agent, "is_llm", False) and super().can_generate(agent)

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        """The helper itself generates nothing; the subclasses below are the actions."""
        return GeneratorResult()

    def bound(self, agent, call: Callable[[], Any]):
        """Run ``call`` with the link and the random stream bound; ``(its value, the writes it collected)``."""
        ctx = self.context
        agent.seed_global_random(ctx.rng)
        binding = http_shim.Binding(
            ctx.link,
            agent,
            ctx.rng,
            round_id=ctx.round_id,
            clock=ctx.clock,
            reciprocal=ctx.reciprocal,
        )
        with http_shim.bind(binding):
            value = call()
        return value, list(binding.actions)

    def run(self, agent, call: Callable[[], None]) -> GeneratorResult:
        seeded = []

        def work():
            # the initial opinions of the agent are written once, at its first turn (F8; the reference does it in its constructor)
            if getattr(agent, "opinions_enabled", False) and not getattr(
                agent, "_opinions_seeded", True
            ):
                agent._opinions_seeded = True
                agent._seed_initial_opinions_if_needed()
                seeded.append(len(http_shim.current().actions))
            call()

        _, actions = self.bound(agent, work)
        result = GeneratorResult(actions)
        if len(actions) == (seeded[0] if seeded else 0):
            result.skipped = "the agent did nothing"
        return result

    # ---- branches of select_action shared by the single-action generators ---------------------------------------

    @staticmethod
    def pick_one(raw: str) -> Optional[str]:
        """``random.sample(candidates, min(1, len(candidates)))[0]`` of the reference (global ``random``)."""
        import random

        candidates = json.loads(raw)
        if not isinstance(candidates, list) or not candidates:
            return None
        return random.sample(candidates, 1)[0]

    def comment_on(self, agent, seed_post_id) -> None:
        """Browse the thread of a seed post, comment on the chosen target and vote on it."""
        tid = self.context.clock
        target = agent._select_comment_target_via_thread_browse(seed_post_id, tid=tid)
        if target is None:
            agent.reaction(seed_post_id, check_follow=False, tid=tid)
            return
        target_post_id = _pid(target.get("post_id", seed_post_id))
        success = agent.comment(
            target_post_id,
            max_length_threads=self.context.max_length_thread_reading,
            tid=tid,
            reply_to_username=target.get("username"),
            reply_to_text=target.get("text"),
            reply_target_depth=target.get("depth"),
            reply_target_meta=target.get("quality_meta"),
        )
        agent.reaction(target_post_id if success else seed_post_id, check_follow=False, tid=tid)


class LLMSelectActionGenerator(LLMGenerator):
    """``select_action``: the model chooses among the candidate actions and the agent carries the choice out."""

    action = "select_action"

    def __init__(self, context, candidates: Optional[List[str]] = None):
        super().__init__(context)
        self.candidates = list(candidates or ["NONE"])

    def generate(self, agent) -> GeneratorResult:
        ctx = self.context
        return self.run(
            agent,
            lambda: agent.select_action(
                tid=ctx.clock,
                actions=list(self.candidates),
                max_length_thread_reading=ctx.max_length_thread_reading,
            ),
        )


class LLMReplyGenerator(LLMGenerator):
    """``reply``: the oldest mention is answered, voted on or ignored."""

    action = "reply"

    def generate(self, agent) -> GeneratorResult:
        ctx = self.context
        return self.run(
            agent,
            lambda: agent.reply(
                tid=ctx.clock, max_length_thread_reading=ctx.max_length_thread_reading
            ),
        )


class LLMPostGenerator(LLMGenerator):
    """A structured post with validation and repair."""

    action = "post"

    def generate(self, agent) -> GeneratorResult:
        return self.run(agent, lambda: agent.post(tid=self.context.clock))


class LLMCommentGenerator(LLMGenerator):
    """Read the feed, browse the thread of a post, choose a style and comment."""

    action = "comment"

    def generate(self, agent) -> GeneratorResult:
        def call():
            seed = self.pick_one(agent.read())
            if seed is not None:
                self.comment_on(agent, _pid(seed))

        return self.run(agent, call)


class LLMSearchGenerator(LLMGenerator):
    """Search by the interests, then as ``comment``."""

    action = "search"

    def generate(self, agent) -> GeneratorResult:
        def call():
            seed = self.pick_one(agent.search())
            if seed is not None:
                self.comment_on(agent, _pid(seed))

        return self.run(agent, call)


class LLMReadGenerator(LLMGenerator):
    """Read the feed, react to a post and decide whether to report it."""

    action = "read"

    def generate(self, agent) -> GeneratorResult:
        def call():
            seed = self.pick_one(agent.read())
            if seed is not None:
                tid = self.context.clock
                agent.reaction(_pid(seed), tid=tid)
                agent.report(_pid(seed), tid=tid)

        return self.run(agent, call)


class LLMFollowGenerator(LLMGenerator):
    """Follow one of the suggested users, drawn by the suggestion weights."""

    action = "follow"

    def generate(self, agent) -> GeneratorResult:
        def call():
            import numpy as np

            candidates = agent.search_follow()
            if len(candidates) > 0:
                total = sum(float(v) for v in candidates.values())
                probs = [float(v) / total for v in candidates.values()]
                selected = np.random.choice([_pid(c) for c in candidates], p=probs, size=1)[0]
                agent.follow(tid=self.context.clock, target=str(selected), action="follow")

        return self.run(agent, call)


class LLMCastGenerator(LLMGenerator):
    """A voting intention on a post of the feed."""

    action = "cast"

    def generate(self, agent) -> GeneratorResult:
        def call():
            seed = self.pick_one(agent.read())
            if seed is not None:
                agent.cast(_pid(seed), tid=self.context.clock)

        return self.run(agent, call)


class LLMShareLinkGenerator(LLMGenerator):
    """``SHARE_LINK`` (and ``NEWS``): an article that matches the interests of the agent, shared with a comment."""

    action = "share_link"

    def generate(self, agent) -> GeneratorResult:
        tid = self.context.clock

        def call():
            article, website = agent.select_link(tid=tid)
            if article and website and not isinstance(article, str):
                agent.share_link(tid=tid, article=article, website=website)

        return self.run(agent, call)


class LLMShareImageGenerator(LLMGenerator):
    """``SHARE_IMAGE``: an unused standalone image, shared with a caption that does not copy its description."""

    action = "share_image"

    def generate(self, agent) -> GeneratorResult:
        tid = self.context.clock

        def call():
            image_post = agent.select_standalone_image(tid=tid)
            if image_post:
                agent.share_image(tid=tid, image_post=image_post)

        return self.run(agent, call)


class LLMImageGenerator(LLMGenerator):
    """``IMAGE``: a comment on an image of the store."""

    action = "image"

    def generate(self, agent) -> GeneratorResult:
        tid = self.context.clock

        def call():
            image, article_id = agent.select_image(tid=tid)
            if image is not None:
                agent.comment_image(image, tid=tid, article_id=article_id)

        return self.run(agent, call)


class LLMShareGenerator(LLMGenerator):
    """``SHARE``: off unless the experiment opens it (the reference asks the federation)."""

    action = "share"

    def generate(self, agent) -> GeneratorResult:
        ctx = self.context
        if not ctx.share_enabled:
            return GeneratorResult(skipped="disabled: reposting is off in the forum")
        tid = ctx.clock

        def call():
            candidates = json.loads(agent.read(article=True))
            if len(candidates) > 0:
                selected = self.pick_one(json.dumps(candidates))
                agent.share(_pid(selected), tid=tid)

        return self.run(agent, call)


LLM_GENERATORS = {
    cls.action: cls
    for cls in (
        LLMSelectActionGenerator,
        LLMReplyGenerator,
        LLMPostGenerator,
        LLMCommentGenerator,
        LLMSearchGenerator,
        LLMReadGenerator,
        LLMFollowGenerator,
        LLMCastGenerator,
        LLMShareLinkGenerator,
        LLMShareImageGenerator,
        LLMImageGenerator,
        LLMShareGenerator,
    )
}
