"""Follow back by a language-model agent: the guards of the reference, the probability, then the model's yes or no."""

import random

import pytest

from tests.support.llm_run import answers, make_llm_agent, stub
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration

PROMPT = "I am the Handler"


class _Link:
    def __init__(self, following):
        self.following = following

    def call(self, method, data):
        assert method == "check_follow_relationship"
        return {"is_following": self.following}


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


def _agents(p):
    me = make_llm_agent("u1", "me")
    me.probability_of_follow_back = p
    other = make_llm_agent("u2", "other")
    return me, other


def test_without_a_probability_the_model_is_never_asked():
    recorder = stub()
    me, other = _agents(0.0)
    assert (
        me.handle_reciprocal_follow_event(other, "follow", "r1", _Link(False), random.Random(1))
        == []
    )
    assert recorder == []


def test_a_yes_follows_back_and_a_no_does_not():
    me, other = _agents(1.0)
    answers(("followed", "YES!"))
    assert me.handle_reciprocal_follow_event(
        other, "follow", "r1", _Link(False), random.Random(1)
    ) == [{"agent": me, "target": "u2", "action": "follow"}]
    recorder = answers(("followed", "NO"))
    assert (
        me.handle_reciprocal_follow_event(other, "follow", "r1", _Link(False), random.Random(1))
        == []
    )
    # the prompt describes the agent that followed, in the words of the reference
    assert "username=other" in recorder[0]["user"] and "follow them back" in recorder[0]["user"]


def test_an_unfollow_is_answered_only_when_the_edge_exists_and_a_follow_only_when_it_does_not():
    me, other = _agents(1.0)
    recorder = answers(("unfollowed", "YES"), ("followed", "YES"))
    assert (
        me.handle_reciprocal_follow_event(other, "unfollow", "r1", _Link(False), random.Random(1))
        == []
    )
    assert (
        me.handle_reciprocal_follow_event(other, "follow", "r1", _Link(True), random.Random(1))
        == []
    )
    assert recorder == []  # the guards come before the model
    assert me.handle_reciprocal_follow_event(
        other, "unfollow", "r1", _Link(True), random.Random(1)
    ) == [{"agent": me, "target": "u2", "action": "unfollow"}]
    assert (
        me.handle_reciprocal_follow_event(me, "follow", "r1", _Link(False), random.Random(1)) == []
    )
