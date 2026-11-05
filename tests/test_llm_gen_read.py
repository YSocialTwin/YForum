"""The read generator: read the feed, react to a post (with the follow evaluations) and decide whether to report it."""

import pytest

from tests.support.llm_run import answers, step_context, stub, world
from YForum.YClient.generators.llm import LLMReadGenerator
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
    return world(tmp_path_factory.mktemp("read"), agents=80)


def _kinds(result):
    return [a.action_type for a in result.actions]


def test_read_reacts_to_a_post_with_like_or_dislike_by_the_model_answer(run):
    answers(
        ("Read the following text critically", "YES. Great post!"),
        ("Classify the following content", "NONE"),
    )
    agent = run.simulator.roster[11]
    result = LLMReadGenerator(step_context(run)).generate(agent)
    kinds = _kinds(result)
    assert "LIKE" in kinds and "DISLIKE" not in kinds and "REPORT" not in kinds


def test_a_no_is_a_dislike_followed_by_the_unfollow_check_and_a_neutral_answer_does_nothing(run):
    recorder = answers(
        ("Read the following text critically", "NO"), ("Classify the following content", "NONE")
    )
    agent = run.simulator.roster[12]
    result = LLMReadGenerator(step_context(run)).generate(agent)
    assert "DISLIKE" in _kinds(result)
    # a dislike always evaluates the unfollow (the handler_follow prompt with the action unfollow)
    assert any("interested in unfollow" in c["user"] for c in recorder)
    answers(
        ("Read the following text critically", "NEUTRAL"),
        ("Classify the following content", "NONE"),
    )
    neutral = LLMReadGenerator(step_context(run)).generate(agent)
    assert not ({"LIKE", "DISLIKE"} & set(_kinds(neutral)))


def test_the_moderation_answer_decides_the_report_and_its_type(run):
    answers(
        ("Read the following text critically", "YES"),
        ("Classify the following content", "REPORT_TOXIC"),
    )
    agent = run.simulator.roster[13]
    result = LLMReadGenerator(step_context(run)).generate(agent)
    report = next(a for a in result.actions if a.action_type == "REPORT")
    assert report.payload["type"] == "toxic" and report.payload["post_id"]
    answers(
        ("Read the following text critically", "YES"),
        ("Classify the following content", "REPORT_OFFENSIVE"),
    )
    result = LLMReadGenerator(step_context(run)).generate(agent)
    assert (
        next(a for a in result.actions if a.action_type == "REPORT").payload["type"] == "offensive"
    )


def test_a_follow_after_a_like_is_one_in_five_and_needs_the_models_yes(run):
    # handler_follow answers YES; the reference then follows only with probability 0.2 (np.random.rand() < 0.2)
    answers(
        ("Read the following text critically", "YES"),
        ("interested in follow", "YES"),
        ("Classify the following content", "NONE"),
    )
    followed = 0
    agent = run.simulator.roster[14]
    for seed in range(40):
        result = LLMReadGenerator(step_context(run, seed=seed)).generate(agent)
        followed += "FOLLOW" in _kinds(result)
    assert 1 <= followed <= 20
