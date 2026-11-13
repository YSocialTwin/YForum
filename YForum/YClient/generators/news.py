# Provenance: adapted from YClientReddit y_client/classes/fake_base_agent.py (commit 7339e56).
# Changes: ``share_link``, ``share_image``, ``comment_image`` and ``select_image`` of the rule-based agent (``FakeAgent``) as methods of ``NewsSelector``, which inherits the copied selection methods of the reference agent (``select_link``, ``select_standalone_image``, ``select_news``); the writes go through ``http_shim`` and come back as actions of the batch; no ``_record_writing_action``
"""Generators of news, images and shared posts (F10): ``share_link``, ``share_image``, ``image`` and ``share``.

They were inert in F5 (Q-30): the server had no news and no image posts. The selection (which article, which image) is
the copied reference code (``select_link``, ``select_standalone_image``, ``select_image``: they read the content store of
the client and the interests of the agent through the link); the rule-based text is the one of ``FakeAgent`` (the title
of the article, ``"shared image"``, ``"image comment"``). The writes are the ``NEWS``, ``IMAGE_POST``,
``COMMENT_IMAGE`` and ``SHARE`` actions of the batch. ``share`` stays off unless the experiment opens it
(``simulation.share_enabled``, federation).
"""

import json
from typing import Any, List

from YForum.YClient import federation
from YForum.YClient.agent import ClientAgent
from YForum.YClient.generators.base import BaseGenerator, GeneratorResult
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent.reference_methods import Agent as ReferenceMethods


def article_payload(agent_id, tid, article, website, text, emotions=None) -> dict:
    """The body of ``/news`` that ``share_link`` of the reference sends."""
    fetched_on = getattr(article, "published", None)
    if fetched_on is None:
        fetched_on = getattr(website, "last_fetched", None)
    try:
        fetched_on = int(fetched_on)
    except (TypeError, ValueError):
        fetched_on = getattr(website, "last_fetched", None)
    return {
        "user_id": agent_id,
        "tweet": text.replace('"', ""),
        "emotions": emotions or [],
        "hashtags": [],
        "mentions": [],
        "tid": tid,
        "title": getattr(article, "title", "") or "",
        "summary": getattr(article, "summary", "") or "",
        "link": getattr(article, "link", "") or "",
        "publisher": getattr(website, "name", ""),
        "rss": getattr(website, "rss", ""),
        "leaning": getattr(website, "leaning", ""),
        "country": getattr(website, "country", ""),
        "language": getattr(website, "language", ""),
        "category": getattr(website, "category", ""),
        "fetched_on": fetched_on,
        "image_url": getattr(article, "image_url", None),
    }


class NewsSelector(ReferenceMethods):
    """The selection methods of the reference agent for an agent that has no language model.

    It carries what those methods read (the user, the persona, the interests and the attention window) and the
    ``FakeAgent`` versions of the methods that write.
    """

    base_url = "yforum://server"
    decision_logging_enabled = False
    decision_logging_endpoint = "/log/agent_decision"
    memory_enabled = False
    llm_v_config: dict = {}

    def __init__(self, agent: ClientAgent):
        self.user_id = agent.user_id
        self.name = agent.name
        self.leaning = agent.profile.leaning
        self.language = agent.profile.language
        self.toxicity = getattr(agent.profile, "toxicity", None)
        self.interests = agent.profile.interests
        self.attention_window = agent.attention_window
        self.posted_image_post_ids = list(getattr(agent, "posted_image_post_ids", []) or [])
        self.emotions = []

    # ---- the writes of FakeAgent ----------------------------------------------------------------------------------

    def _record_writing_action(self):
        return None

    def share_link(self, tid, article, website):
        """A link shared with the title of the article as text."""
        if not article or not website:
            return None
        post_text = f"{getattr(article, 'title', '') or ''}".strip() or "shared link"
        post_text = self._Agent__clean_text(post_text)
        if len(post_text) < 3:
            post_text = "shared link"
        body = article_payload(self.user_id, tid, article, website, post_text)
        return http_shim.post(f"{self.base_url}/news", data=json.dumps(body))

    def share_image(self, tid, image_post):
        """A standalone image shared with the text ``shared image`` and the interests of the agent as topics."""
        if image_post is None:
            return None
        interests, _ = self._Agent__get_interests(tid)
        post_text = self._Agent__clean_text("shared image")
        if len(post_text) < 3:
            post_text = "shared image"
        body = {
            "user_id": self.user_id,
            "tweet": post_text.replace('"', ""),
            "image_url": image_post.url,
            "image_description": image_post.description or "image description",
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": tid,
            "topics": interests,
        }
        response = http_shim.post(f"{self.base_url}/image_post", data=json.dumps(body))
        posted = set(self.posted_image_post_ids)
        posted.add(int(image_post.id))
        self.posted_image_post_ids = sorted(posted)
        return response

    def comment_image(self, image, tid, article_id=None):
        """A comment ``image comment`` on an image."""
        if image is None:
            return None
        post_text = self._Agent__clean_text("image comment")
        if len(post_text) < 3:
            post_text = "image comment"
        body = {
            "user_id": self.user_id,
            "text": post_text.replace('"', ""),
            "emotions": [],
            "hashtags": [],
            "tid": tid,
            "image_url": image.url,
            "image_description": image.description or "image description",
            "article_id": article_id,
        }
        return http_shim.post(f"{self.base_url}/comment_image", data=json.dumps(body))

    def select_image(self, tid):
        """An image of the store with a description (``image description`` when it has none), as ``FakeAgent``."""
        from YForum.YClient import content_store

        image = content_store.get_random_image()
        if image is None:
            return None, None
        if image.description is None:
            image = content_store.save_image_description(image.id, "image description")
        return image, None


class NewsGenerator(BaseGenerator):
    """Runs a method of the selector with the link and the random stream of the step bound."""

    def selector(self, agent: ClientAgent) -> NewsSelector:
        return NewsSelector(agent)

    def bound(self, agent: ClientAgent, call) -> List[Any]:
        ctx = self.context
        binding = http_shim.Binding(
            ctx.link,
            agent,
            ctx.rng,
            round_id=ctx.round_id,
            clock=ctx.clock,
            reciprocal=ctx.reciprocal,
        )
        with http_shim.bind(binding):
            call()
        return list(binding.actions)

    def result(self, actions: List[Any], why: str) -> GeneratorResult:
        return GeneratorResult(actions) if actions else GeneratorResult(skipped=why)


class ShareLinkGenerator(NewsGenerator):
    action = "share_link"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        sel = self.selector(agent)
        clock = self.context.clock

        def call():
            article, website = sel.select_link(tid=clock)
            if article and website and not isinstance(article, str):
                sel.share_link(tid=clock, article=article, website=website)

        return self.result(self.bound(agent, call), "no article to share")


class ShareImageGenerator(NewsGenerator):
    action = "share_image"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        sel = self.selector(agent)
        clock = self.context.clock

        def call():
            image_post = sel.select_standalone_image(tid=clock)
            if image_post:
                sel.share_image(tid=clock, image_post=image_post)
                agent.posted_image_post_ids = sel.posted_image_post_ids

        return self.result(self.bound(agent, call), "no image to share")


class ImageGenerator(NewsGenerator):
    action = "image"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        sel = self.selector(agent)
        clock = self.context.clock

        def call():
            image, article_id = sel.select_image(tid=clock)
            if image is not None:
                sel.comment_image(image, tid=clock, article_id=article_id)

        return self.result(self.bound(agent, call), "no image to comment")


class ShareGenerator(NewsGenerator):
    """SHARE: a post of the feed is shared; off unless the experiment opens it (the reference asks the federation)."""

    action = "share"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        ctx = self.context
        if not ctx.share_enabled:
            return GeneratorResult(
                skipped="disabled: reposting is off in the forum (the reference filters it unless federation allows it)"
            )
        rec = agent.content_rec_sys
        if rec is None:
            return GeneratorResult(skipped="no recommender")
        answer = ctx.link.call("read", rec.request(agent.user_id, True))
        candidates = list(answer) if isinstance(answer, list) else []
        if not candidates:
            return GeneratorResult(skipped="nothing to share")
        post_id = ctx.rng.choice(candidates)
        article = ctx.link.call("get_article", {"post_id": post_id})
        if not isinstance(article, dict) or "status" in article:
            return GeneratorResult(skipped="the post has no article")
        return GeneratorResult(
            [
                self.dto(
                    agent,
                    "SHARE",
                    post_id=post_id,
                    text="share",
                    emotions=None,
                    hashtags=None,
                    mentions=None,
                    **federation.share_fields(agent.user_id, "share"),
                ),
                self.dto(agent, "SET_INTERESTS", post_id=post_id),
            ]
        )
