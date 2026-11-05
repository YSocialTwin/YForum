"""The cast generator: a voting intention (RIGHT, LEFT or NONE) on a post of the feed."""

import pytest

from tests.support.llm_run import answers, step_context, world
from YForum.YClient.generators.llm import LLMCastGenerator
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration

SURVEY = "You are participating in an electoral survey"


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    return world(tmp_path_factory.mktemp("cast"), agents=50)


@pytest.mark.parametrize(
    "reply,vote", [("RIGHT", "R"), ("Left!", "D"), ("none", "U"), ("I would rather not say", None)]
)
def test_the_models_answer_is_the_vote(run, reply, vote):
    recorder = answers((SURVEY, reply))
    agent = run.simulator.roster[5]
    result = LLMCastGenerator(step_context(run)).generate(agent)
    assert len(recorder) == 1 and recorder[0]["user"].startswith(SURVEY)
    if vote is None:
        assert result.actions == []  # an answer that is none of the three tokens is not a vote
    else:
        (action,) = result.actions
        assert action.action_type == "CAST" and action.payload["vote"] == vote
        assert action.payload["content_type"] == "Post" and action.payload["post_id"]


def test_the_vote_is_accepted_by_the_server(run):
    answers((SURVEY, "RIGHT"))
    agent = run.simulator.roster[6]
    result = LLMCastGenerator(step_context(run)).generate(agent)
    outcome = run.link.call("apply_actions", run.client_id, result.actions)
    assert all(o.success for o in outcome), [o.error for o in outcome]
