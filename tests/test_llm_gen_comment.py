"""The comment generator: read the feed, browse the thread, pick a style, write the reply with the style's prompt."""

import pytest

from tests.support.llm_run import answers, step_context, stub, world
from YForum.YClient.generators.llm import LLMCommentGenerator
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration

BROWSE = "You are browsing a Reddit thread"
STYLE = "select ONE response style, or 0 to SKIP"


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


# the vote is not what these tests are about: it is fixed, so the number of model calls before it cannot change the outcome
REACTION = "Read the following text critically"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    return world(tmp_path_factory.mktemp("comment"), agents=80)


def _comment(run, index=7, seed=5):
    agent = run.simulator.roster[index]
    agent.reset_round_post_count()
    agent._recent_generated_comments = []
    return agent, LLMCommentGenerator(step_context(run, seed=seed)).generate(agent)


def _kinds(result):
    return [a.action_type for a in result.actions]


def test_the_comment_goes_through_browse_style_and_the_style_prompt(run):
    recorder = answers(
        (BROWSE, "1"),
        (STYLE, "1"),
        ("YOU ARE REPLYING TO", "I would push back on that a little."),
        (REACTION, "YES"),
    )
    agent, result = _comment(run)
    assert "COMMENT" in _kinds(result)
    comment = next(a for a in result.actions if a.action_type == "COMMENT").payload
    assert comment["text"] == "I would push back on that a little."
    assert comment["client_action_id"] and comment["post_id"]
    # the three model calls of the comment, in order: where to reply, how to reply, the reply
    calls = [c["user"] for c in recorder]
    browse = next(i for i, u in enumerate(calls) if u.startswith(BROWSE))
    style = next(i for i, u in enumerate(calls) if STYLE in u)
    write = next(i for i, u in enumerate(calls) if "YOU ARE REPLYING TO" in u)
    assert browse < style < write
    # the agent votes on the post it commented on (without a follow check) and updates its interests
    assert {"LIKE", "DISLIKE"} & set(_kinds(result)) and "SET_INTERESTS" in _kinds(result)
    assert agent.writing_actions_this_round == 1


def test_the_parent_author_is_mentioned_and_the_text_is_a_plain_reply(run):
    answers((BROWSE, "1"), (STYLE, "1"), ("YOU ARE REPLYING TO", '"Fair point: but not for me."'))
    agent, result = _comment(run)
    comment = next(a for a in result.actions if a.action_type == "COMMENT").payload
    assert (
        '"' not in comment["text"] and ":" not in comment["text"]
    )  # cleaned as the reference does
    assert comment["mentions"] and all(m.startswith("@") for m in comment["mentions"])
    assert agent.name not in comment["mentions"]


def test_a_skip_from_the_style_selector_declines_the_comment_but_the_agent_still_votes(run):
    recorder = answers((BROWSE, "1"), (STYLE, "0"), (REACTION, "YES"))
    _, result = _comment(run)
    assert "COMMENT" not in _kinds(result) and {"LIKE", "DISLIKE"} & set(_kinds(result))
    assert not any("YOU ARE REPLYING TO" in c["user"] for c in recorder)


def test_an_answer_that_is_not_an_option_while_browsing_means_no_comment_and_no_style_call(run):
    recorder = answers((BROWSE, "99"), (REACTION, "YES"))
    _, result = _comment(run)
    assert "COMMENT" not in _kinds(result) and {"LIKE", "DISLIKE"} & set(_kinds(result))
    assert not any(STYLE in c["user"] for c in recorder)


def test_a_reply_longer_than_the_comment_limit_is_cut(run):
    long_reply = " ".join(f"Point {i} is worth a longer discussion." for i in range(30))
    answers((BROWSE, "1"), (STYLE, "1"), ("YOU ARE REPLYING TO", long_reply))
    agent, result = _comment(run)
    comment = next(a for a in result.actions if a.action_type == "COMMENT").payload
    assert (
        len(comment["text"]) <= agent.comment_max_chars + 40 and "Point 29" not in comment["text"]
    )


def test_an_empty_feed_gives_no_actions(run):
    recorder = stub()
    agent = run.simulator.roster[9]
    original = run.link.call

    class Empty:
        local = True
        server = run.link.server

        def call(self, method, *args, **kw):
            return [] if method == "read" else original(method, *args, **kw)

    ctx = step_context(run)
    ctx.link = Empty()
    result = LLMCommentGenerator(ctx).generate(agent)
    assert result.actions == [] and result.skipped and recorder == []
