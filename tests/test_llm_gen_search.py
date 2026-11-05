"""The search generator: search by the interests of the agent, then as the comment generator."""

import pytest

from tests.support.llm_run import answers, step_context, stub, world
from YForum.YClient.generators.llm import LLMSearchGenerator
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration

BROWSE = "You are browsing a Reddit thread"
STYLE = "select ONE response style, or 0 to SKIP"


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    return world(tmp_path_factory.mktemp("search"), agents=120, days=2)


def _kinds(result):
    return [a.action_type for a in result.actions]


def test_the_search_uses_the_interests_of_the_agent_and_then_comments(run):
    recorder = answers(
        (BROWSE, "1"), (STYLE, "1"), ("YOU ARE REPLYING TO", "Searching paid off, nice thread.")
    )
    agent = next(
        a
        for a in run.simulator.roster
        if run.link.call("search", dict(a.content_rec_sys.search_request(), uid=a.user_id))
    )
    result = LLMSearchGenerator(step_context(run)).generate(agent)
    assert "COMMENT" in _kinds(result) and any(BROWSE in c["user"] for c in recorder)


def test_the_search_finds_nothing_when_the_agent_has_no_hashtags(run):
    recorder = stub()
    agent = next(
        a
        for a in run.simulator.roster
        if not run.link.call("search", dict(a.content_rec_sys.search_request(), uid=a.user_id))
    )
    result = LLMSearchGenerator(step_context(run)).generate(agent)
    assert result.actions == [] and result.skipped and recorder == []
