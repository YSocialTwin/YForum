"""Rule-based generators of the forum actions: what ``FakeAgent`` of the reference client does, call by call.

The text is constant (``"sample post"``, ``"comment"``), a reaction is a like or a dislike by a coin flip, a vote is
right, left or undecided by chance, and a post takes one topic drawn with probability proportional to the topic's
count in the attention window. Where the reference makes an HTTP call whose answer does not change what is written
(the thread, the post text, the sentiment) the generator makes no call. The interest updates the reference client
sends after a post, a comment and a reaction (``/set_user_interests``) become a ``SET_INTERESTS`` action.

News, images and shared posts need parts of the server that arrive in F8 and F10. Their generators exist, answer
that they are inert and produce nothing, which is what the reference does when it has no feed or image to offer.
"""

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.generators.base import BaseGenerator, GeneratorResult
from YForum.YClient.topic_sampling_random import pick_topic_index

POST_TEXT = "sample post"
COMMENT_TEXT = "comment"


class RuleBasedGenerator(BaseGenerator):
    """Calls shared by the generators."""

    # ---- reads --------------------------------------------------------------------------------------------------

    def read(self, agent: ClientAgent, articles: bool = False) -> List[str]:
        rec = agent.content_rec_sys
        if rec is None:
            return []
        answer = self.context.link.call("read", rec.request(agent.user_id, articles))
        return list(answer) if isinstance(answer, list) else []

    def search(self, agent: ClientAgent) -> List[str]:
        rec = agent.content_rec_sys
        if rec is None:
            return []
        body = rec.search_request()
        body["uid"] = agent.user_id
        answer = self.context.link.call("search", body)
        return list(answer) if isinstance(answer, list) else []

    def interests(self, agent: ClientAgent) -> Tuple[List[str], List[str]]:
        """One topic (name, id) drawn by its count in the attention window, or two empty lists."""
        n = len(agent.profile.interests) if agent.profile.interests else 0
        data = self.context.link.call(
            "get_user_interests",
            {
                "user_id": agent.user_id,
                "round_id": self.context.round_id,
                "n_interests": n,
                "time_window": agent.attention_window,
            },
        )
        if not isinstance(data, list):
            return [], []
        index = pick_topic_index(data, self.context.rng)
        if index is None:
            return [], []
        return [data[index]["topic"]], [data[index]["id"]]

    # ---- writes (returned, never sent) --------------------------------------------------------------------------

    def comment_actions(self, agent: ClientAgent, post_id: str) -> List[ActionDTO]:
        round_id = self.context.round_id
        digest = hashlib.sha1(
            (
                f"{agent.user_id}|{round_id}|{post_id}|"
                + re.sub(r"\s+", " ", COMMENT_TEXT.lower()).strip()
            ).encode("utf-8")
        ).hexdigest()[:40]
        actions = [
            self.dto(
                agent,
                "COMMENT",
                post_id=post_id,
                text=COMMENT_TEXT,
                emotions=None,
                hashtags=None,
                mentions=None,
                client_action_id="fakecmt_" + digest,
            )
        ]
        if agent.probability_of_secondary_follow > 0:
            followed, extra = self.evaluate_follow(agent, post_id, "follow")
            actions += extra
        else:
            followed = None
        actions.append(self.dto(agent, "SET_INTERESTS", post_id=post_id))
        if agent.probability_of_secondary_follow > 0 and followed is None:
            actions += self.evaluate_follow(agent, post_id, "unfollow")[1]
        return actions

    def reaction_actions(
        self, agent: ClientAgent, post_id: str, check_follow: bool = True
    ) -> List[ActionDTO]:
        decision = self.context.rng.choice(["YES", "NO"])
        actions: List[ActionDTO] = []
        if decision == "YES":
            kind, flag = "LIKE", "follow"
        else:
            kind, flag = "DISLIKE", "unfollow"
            if agent.probability_of_secondary_follow > 0:
                actions += self.evaluate_follow(agent, post_id, flag)[1]
        actions.append(self.dto(agent, kind, post_id=post_id))
        if agent.probability_of_secondary_follow > 0 and check_follow and flag == "follow":
            actions += self.evaluate_follow(agent, post_id, flag)[1]
        actions.append(self.dto(agent, "SET_INTERESTS", post_id=post_id))
        return actions

    def evaluate_follow(
        self, agent: ClientAgent, post_id: str, action: str
    ) -> Tuple[Optional[str], List[ActionDTO]]:
        """The secondary follow of the reference: with probability p, a coin flip, then follow or unfollow the author."""
        p = agent.probability_of_secondary_follow
        if p <= 0 or self.context.rng.random() > p:
            return None, []
        if self.context.rng.choice(["YES", "NO"]) != "YES":
            return None, []
        return action, self.follow_actions(agent, post_id=post_id, action=action)

    def follow_actions(
        self,
        agent: ClientAgent,
        target: Optional[str] = None,
        post_id: Optional[str] = None,
        action: str = "follow",
        reciprocal_check: bool = True,
    ) -> List[ActionDTO]:
        if post_id is not None:
            info = self.context.link.call("get_username_from_post", {"post_id": post_id})
            if not isinstance(info, dict) or info.get("status") != 200:
                return []
            target = info.get("user_id")
        if not target:
            return []
        kind = "UNFOLLOW" if action == "unfollow" else "FOLLOW"
        actions = [self.dto(agent, kind, target=str(target))]
        if reciprocal_check and self.context.reciprocal is not None:
            for reply in self.context.reciprocal(agent, str(target), action):
                reply_kind = "UNFOLLOW" if reply["action"] == "unfollow" else "FOLLOW"
                actions.append(self.dto(reply["agent"], reply_kind, target=reply["target"]))
        return actions

    @staticmethod
    def pick(candidates: List[Any], rng) -> Any:
        return rng.choice(candidates)


class PostGenerator(RuleBasedGenerator):
    action = "post"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        names, ids = self.interests(agent)
        actions = [
            self.dto(
                agent,
                "POST",
                tweet=POST_TEXT,
                emotions=None,
                hashtags=None,
                mentions=None,
                topics=ids,
            )
        ]
        if names:
            actions.append(self.dto(agent, "SET_INTERESTS", topics=names))
        return GeneratorResult(actions)


class CommentGenerator(RuleBasedGenerator):
    """Comment on a post of the feed, then react to it (without a follow check)."""

    action = "comment"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        candidates = self.read(agent)
        if not candidates:
            return GeneratorResult(skipped="nothing to read")
        post_id = self.pick(candidates, self.context.rng)
        return GeneratorResult(
            self.comment_actions(agent, post_id)
            + self.reaction_actions(agent, post_id, check_follow=False)
        )


class ReadGenerator(RuleBasedGenerator):
    """Read the feed and react to one post (the reference rule-based agent never reports)."""

    action = "read"
    report_probability = 0.0

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        candidates = self.read(agent)
        if not candidates:
            return GeneratorResult(skipped="nothing to read")
        post_id = self.pick(candidates, self.context.rng)
        actions = self.reaction_actions(agent, post_id, check_follow=True)
        if self.report_probability > 0 and self.context.rng.random() < self.report_probability:
            actions.append(self.dto(agent, "REPORT", post_id=post_id, type="toxic"))
        return GeneratorResult(actions)


class SearchGenerator(RuleBasedGenerator):
    """Search by the interests and comment on a result, then react to it."""

    action = "search"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        candidates = self.search(agent)
        if not candidates:
            return GeneratorResult(skipped="nothing found")
        post_id = self.pick(candidates, self.context.rng)
        return GeneratorResult(
            self.comment_actions(agent, post_id)
            + self.reaction_actions(agent, post_id, check_follow=False)
        )


class FollowGenerator(RuleBasedGenerator):
    """Follow one of the suggested users, drawn by the suggestion weights (only with a daily follow probability)."""

    action = "follow"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        if agent.probability_of_daily_follow <= 0 or agent.follow_rec_sys is None:
            return GeneratorResult(skipped="follow disabled")
        candidates = self.context.link.call(
            "follow_suggestions", agent.follow_rec_sys.request(agent.user_id)
        )
        if not isinstance(candidates, dict) or "status" in candidates or not candidates:
            return GeneratorResult(skipped="no suggestions")
        ids = list(candidates)
        weights = [float(candidates[i]) for i in ids]
        if sum(weights) <= 0:
            return GeneratorResult(skipped="no suggestions")
        target = self.context.rng.choices(ids, weights=weights, k=1)[0]
        return GeneratorResult(self.follow_actions(agent, target=target, action="follow"))


class CastGenerator(RuleBasedGenerator):
    """Vote on a post of the feed: right, left or undecided by chance."""

    action = "cast"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        candidates = self.read(agent)
        if not candidates:
            return GeneratorResult(skipped="nothing to read")
        post_id = self.pick(candidates, self.context.rng)
        decision = self.context.rng.choice(["RIGHT", "LEFT", "NONE"])
        vote = {"RIGHT": "R", "LEFT": "D", "NONE": "U"}[decision]
        return GeneratorResult(
            [self.dto(agent, "CAST", post_id=post_id, vote=vote, content_type="Post")]
        )


class ReplyGenerator(RuleBasedGenerator):
    """Answer the oldest open mention with a comment."""

    action = "reply"

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        rec = agent.content_rec_sys
        if rec is None:
            return GeneratorResult(skipped="no recommender")
        body = rec.search_request()
        body["uid"] = agent.user_id
        answer = self.context.link.call("read_mentions", body)
        post_id = None
        if isinstance(answer, list) and answer:
            post_id = answer[0]
        elif isinstance(answer, dict) and "status" not in answer:
            post_id = answer.get("post_id")
        if not post_id:
            return GeneratorResult(skipped="no mention")
        return GeneratorResult(self.comment_actions(agent, post_id))


class InertGenerator(BaseGenerator):
    """A generator whose action needs a part of the server that is not there yet (F8 and F10)."""

    reason = ""

    def generate(self, agent: ClientAgent) -> GeneratorResult:
        return GeneratorResult(skipped=self.reason)


class ShareLinkGenerator(InertGenerator):
    action = "share_link"
    reason = "inert until F8: the server has no news (articles and websites)"


class ShareImageGenerator(InertGenerator):
    action = "share_image"
    reason = "inert until F10: the server has no image posts"


class ImageGenerator(InertGenerator):
    action = "image"
    reason = "inert until F10: the server has no images"


class ShareGenerator(InertGenerator):
    """SHARE is off unless the experiment opens it (federation); the server has no processor for it yet."""

    action = "share"
    reason = "disabled: reposting is off in the forum (the reference filters it unless federation allows it)"


DEFAULT_GENERATORS: Dict[str, type] = {
    cls.action: cls
    for cls in (
        PostGenerator,
        CommentGenerator,
        ReadGenerator,
        SearchGenerator,
        FollowGenerator,
        CastGenerator,
        ReplyGenerator,
        ShareLinkGenerator,
        ShareImageGenerator,
        ImageGenerator,
        ShareGenerator,
    )
}
