"""The reply generator: a mention is answered, voted on or ignored, within the guardrails of the reference."""

import re

import pytest

from tests.support.llm_run import step_context, world
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.generators.llm import LLMReplyGenerator
from YForum.YClient.llm import direct
from YForum.YClient.llm.stub import StubBackend

pytestmark = pytest.mark.integration

DECISION = "You have a Reddit notification"


class Chooser(StubBackend):
    """The stub, except that the mention decision picks the option called ``want`` (the options are shuffled)."""

    def __init__(self, want):
        super().__init__()
        self.want = want

    def complete(self, *, system, user, llm_config):
        if user.startswith(DECISION):
            found = re.search(rf"^(\d+)\. {self.want}\b", user, re.MULTILINE)
            reply = found.group(1) if found else "99"
            self.calls.append({"kind": "decision", "system": system, "user": user, "reply": reply})
            return reply
        return super().complete(system=system, user=user, llm_config=llm_config)


def choose(want):
    recorder = direct.Recorder()
    direct.set_backend(Chooser(want), recorder)
    return recorder


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture
def run(tmp_path):
    return world(tmp_path, agents=40)


def mention(run, author, target, text="@{name} what do you think about this"):
    """``author`` writes a post that mentions ``target`` (the server lists it in the target's mentions)."""
    body = text.format(name=target.name)
    outcome = run.link.call(
        "apply_actions",
        run.client_id,
        [
            ActionDTO(
                agent_id=author.user_id,
                action_type="POST",
                payload={
                    "tweet": body,
                    "hashtags": [],
                    "mentions": [f"@{target.name}"],
                    "topics": [],
                },
            )
        ],
    )
    assert outcome[0].success, outcome[0].error
    assert run.sql("select count(*) from mentions where answered = 0")[0][0] >= 1


def reply(run, agent, seed=5, **ctx):
    return LLMReplyGenerator(step_context(run, seed=seed)).generate(agent)


def test_no_mention_no_model_call(run):
    recorder = choose("REPLY")
    result = reply(run, run.simulator.roster[1])
    assert result.actions == [] and recorder == []


def test_a_reply_is_a_comment_on_the_mention_and_the_guardrails_are_updated(run):
    a, b = run.simulator.roster[1], run.simulator.roster[2]
    mention(run, a, b)
    recorder = choose("REPLY")
    result = reply(run, b)
    kinds = [x.action_type for x in result.actions]
    assert "COMMENT" in kinds
    comment = next(x for x in result.actions if x.action_type == "COMMENT").payload
    assert comment["post_id"] and a.name in " ".join(comment["mentions"])
    assert b.replies_this_round == 1 and b.last_replied_to[a.user_id] == step_context(run).clock
    decision = next(c for c in recorder if c["user"].startswith(DECISION))
    assert re.search(r"^\d+\. REPLY\b", decision["user"], re.MULTILINE)  # the option was offered


def test_an_upvote_is_a_like_and_a_downvote_a_dislike_and_ignore_does_nothing(run):
    a, b = run.simulator.roster[1], run.simulator.roster[2]
    mention(run, a, b)
    choose("UPVOTE")
    assert "LIKE" in [x.action_type for x in reply(run, b).actions]
    mention(run, a, b)
    choose("DOWNVOTE")
    assert "DISLIKE" in [x.action_type for x in reply(run, b).actions]
    mention(run, a, b)
    choose("IGNORE")
    assert reply(run, b).actions == []


def test_the_per_round_budget_removes_the_reply_option(run):
    a, b = run.simulator.roster[1], run.simulator.roster[2]
    mention(run, a, b)
    b.replies_this_round = b.max_replies_per_round
    recorder = choose("REPLY")
    result = reply(run, b)
    decision = next(c for c in recorder if c["user"].startswith(DECISION))
    assert not re.search(r"^\d+\. REPLY\b", decision["user"], re.MULTILINE)
    assert "per-round reply budget reached" in decision["user"] and result.actions == []


def test_a_recent_reply_to_the_same_user_blocks_the_next_one_until_the_cooldown_ends(run):
    a, b = run.simulator.roster[1], run.simulator.roster[2]
    mention(run, a, b)
    ctx = step_context(run)
    b.last_replied_to[a.user_id] = ctx.clock - 1
    recorder = choose("REPLY")
    reply(run, b)
    decision = next(c for c in recorder if c["user"].startswith(DECISION))
    assert "cooldown active for this user" in decision["user"]
    mention(run, a, b)
    b.last_replied_to[a.user_id] = ctx.clock - b.reply_cooldown_rounds
    recorder = choose("REPLY")
    reply(run, b)
    decision = next(c for c in recorder if c["user"].startswith(DECISION))
    assert "cooldown active" not in decision["user"]
