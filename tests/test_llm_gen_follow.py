"""The follow generator: one of the suggested users, drawn by the suggestion weights (as ``select_action`` FOLLOW)."""

import pytest

from tests.support.llm_run import step_context, stub, world
from YForum.YClient.generators.llm import LLMFollowGenerator
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture(scope="module")
def run(
    tmp_path_factory,
):
    return world(tmp_path_factory.mktemp("follow"), agents=90, days=2)


def with_suggestions(run):
    """The first agent of the roster that the follow recommender has candidates for (depends on what the run wrote)."""
    for agent in run.simulator.roster:
        suggestions = run.link.call(
            "follow_suggestions", agent.follow_rec_sys.request(agent.user_id)
        )
        if suggestions and "status" not in suggestions:
            return agent, suggestions
    raise AssertionError("no agent has follow suggestions in this world")


def test_the_agent_follows_a_suggested_user_without_calling_the_model(run):
    recorder = stub()
    agent, suggestions = with_suggestions(run)
    assert suggestions and "status" not in suggestions
    result = LLMFollowGenerator(step_context(run)).generate(agent)
    assert [a.action_type for a in result.actions][:1] == ["FOLLOW"]
    target = result.actions[0].payload["target"]
    assert target in suggestions and result.actions[0].agent_id == agent.user_id
    assert recorder == []  # choosing whom to follow is not a model decision


def test_the_draw_follows_the_suggestion_weights(run):
    stub()
    agent, suggestions = with_suggestions(run)
    counts = {}
    for seed in range(300):
        result = LLMFollowGenerator(step_context(run, seed=seed)).generate(agent)
        target = result.actions[0].payload["target"]
        counts[target] = counts.get(target, 0) + 1
    best = max(suggestions, key=lambda k: float(suggestions[k]))
    worst = min(suggestions, key=lambda k: float(suggestions[k]))
    assert counts.get(best, 0) >= counts.get(worst, 0)
    assert set(counts) <= set(suggestions)


def test_no_suggestions_no_action(run):
    original = run.link.call

    class NoSuggestions:
        local = True
        server = run.link.server

        def call(self, method, *args, **kw):
            return {} if method == "follow_suggestions" else original(method, *args, **kw)

    ctx = step_context(run)
    ctx.link = NoSuggestions()
    result = LLMFollowGenerator(ctx).generate(run.simulator.roster[3])
    assert result.actions == [] and result.skipped
