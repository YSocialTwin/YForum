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


def test_voting_runs_end_to_end_when_the_experiment_enables_it(tmp_path):
    """F8: with ``cast`` in the action likelihoods the whole client (scheduler, generator, batch, server) writes votes."""
    import sqlite3

    from tests.support.client_stub import LocalRun
    from tests.support.llm_run import llm_client_config

    config = llm_client_config(
        simulation={
            "starting_agents": 40,
            "actions_likelihood": {
                "post": 0.2,
                "comment": 0.2,
                "read": 0.1,
                "search": 0.1,
                "cast": 0.4,
            },
        }
    )
    run = LocalRun(tmp_path, config).start().run_days(1)
    assert "CAST" in run.simulator.scheduler.actions
    con = sqlite3.connect(str(tmp_path / "server.db"))
    try:
        votes = con.execute("SELECT COUNT(*) FROM voting").fetchone()[0]
    finally:
        con.close()
    assert votes > 0
