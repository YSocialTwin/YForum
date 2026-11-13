"""Port of ``test_follow_back_pipeline`` of the reference client.

How the reference test maps to YForum (the follow cascade of the reference, call by call):

* ``Agent.follow`` posts ``/follow`` and tells the client, which asks the followed agent whether it follows back ->
  ``follow_actions`` returns the FOLLOW or UNFOLLOW action and asks the ``reciprocal`` hook of the context.
* ``handle_reciprocal_follow_event`` follows back only when the reverse edge is missing and unfollows back only when it
  exists -> ``ClientAgent.handle_reciprocal_follow_event`` with the server's ``check_follow_relationship``.
* ``__evaluate_follow`` -> ``evaluate_follow`` of the rule-based generators.
* ``FakeAgent.follow(post_id=...)`` resolves the author of the post by the server -> ``get_username_from_post``.

The reference never follows in the library path (probabilities 0 and ``FakeAgent.follow`` rejects the numpy integers
``np.random.choice`` returns); YForum does not copy that bug (Q-5), so these paths work when the probabilities are set.
"""

import random

import pytest

from tests.support.client_stub import StubLink, fixed_choice, make_agent, make_context
from YForum.YClient.generators.rule_based import CommentGenerator as RuleBasedGenerator

pytestmark = pytest.mark.unit


def test_follow_dispatches_reciprocal_event():
    seen = []
    link = StubLink()
    ctx = make_context(
        link, reciprocal=lambda actor, target, action: seen.append((actor, target, action)) or []
    )
    agent = make_agent("7")

    actions = RuleBasedGenerator(ctx).follow_actions(agent, target="11", action="unfollow")

    assert [(a.agent_id, a.action_type, a.payload) for a in actions] == [
        ("7", "UNFOLLOW", {"target": "11"})
    ]
    assert seen == [(agent, "11", "unfollow")]


def test_a_reciprocal_answer_adds_the_followed_agents_action():
    other = make_agent("11", "other")
    ctx = make_context(
        StubLink(),
        reciprocal=lambda actor, target, action: [
            {"agent": other, "target": actor.user_id, "action": action}
        ],
    )
    actions = RuleBasedGenerator(ctx).follow_actions(make_agent("7"), target="11", action="follow")
    assert [(a.agent_id, a.action_type, a.payload["target"]) for a in actions] == [
        ("7", "FOLLOW", "11"),
        ("11", "FOLLOW", "7"),
    ]


def test_handle_reciprocal_follow_event_applies_unfollow_only_when_edge_exists():
    link = StubLink(check_follow_relationship={"status": 200, "is_following": True})
    agent = make_agent("11")
    agent.probability_of_follow_back = 1.0
    source = make_agent("7")

    result = agent.handle_reciprocal_follow_event(source, "unfollow", "r8", link, random.Random(1))

    assert result == [{"agent": agent, "target": "7", "action": "unfollow"}]
    # the edge asked about is "agent follows source" (the stored direction is inverted, Q-23)
    assert link.calls == [("check_follow_relationship", ({"follower_id": "7", "user_id": "11"},))]


def test_handle_reciprocal_follow_event_skips_unfollow_without_existing_edge():
    link = StubLink(check_follow_relationship={"status": 200, "is_following": False})
    agent = make_agent("11")
    agent.probability_of_follow_back = 1.0
    assert (
        agent.handle_reciprocal_follow_event(
            make_agent("7"), "unfollow", "r8", link, random.Random(1)
        )
        == []
    )


def test_follow_back_skips_a_follow_when_the_reverse_edge_exists():
    link = StubLink(check_follow_relationship={"status": 200, "is_following": True})
    agent = make_agent("11")
    agent.probability_of_follow_back = 1.0
    assert (
        agent.handle_reciprocal_follow_event(
            make_agent("7"), "follow", "r8", link, random.Random(1)
        )
        == []
    )


def test_follow_back_is_off_when_the_probability_is_zero_and_never_answers_to_itself():
    link = StubLink(check_follow_relationship={"status": 200, "is_following": False})
    agent = make_agent("11")
    assert (
        agent.handle_reciprocal_follow_event(
            make_agent("7"), "follow", "r8", link, random.Random(1)
        )
        == []
    )
    agent.probability_of_follow_back = 1.0
    assert agent.handle_reciprocal_follow_event(agent, "follow", "r8", link, random.Random(1)) == []
    assert (
        agent.handle_reciprocal_follow_event(
            make_agent("7"), "follow", "r8", link, random.Random(1)
        )
        != []
    )


def test_secondary_unfollow_evaluation_uses_follow_runtime():
    link = StubLink(get_username_from_post={"status": 200, "user_id": "11", "username": "peer"})
    ctx = make_context(link)
    ctx.rng.random = lambda: 0.0  # the probability draw passes
    ctx.rng.choice = fixed_choice("YES")  # the coin flip says yes
    source = make_agent("7")
    source.probability_of_secondary_follow = 1.0

    action, actions = RuleBasedGenerator(ctx).evaluate_follow(source, "post-14", "unfollow")

    assert action == "unfollow"
    assert [(a.action_type, a.payload) for a in actions] == [("UNFOLLOW", {"target": "11"})]
    assert link.calls == [("get_username_from_post", ({"post_id": "post-14"},))]


def test_secondary_follow_is_off_at_probability_zero():
    ctx = make_context(StubLink())
    assert RuleBasedGenerator(ctx).evaluate_follow(make_agent("7"), "p", "follow") == (None, [])
    assert ctx.link.calls == []


def test_forum_fake_follow_resolves_post_author_via_username_lookup():
    link = StubLink(get_username_from_post={"status": 200, "user_id": "11", "username": "peer"})
    ctx = make_context(link)
    agent = make_agent("7")

    actions = RuleBasedGenerator(ctx).follow_actions(agent, post_id="99", action="follow")

    assert [(a.agent_id, a.action_type, a.payload) for a in actions] == [
        ("7", "FOLLOW", {"target": "11"})
    ]


def test_a_post_with_no_author_gives_no_action():
    ctx = make_context(StubLink(get_username_from_post={"error": "Post not found", "status": 404}))
    assert RuleBasedGenerator(ctx).follow_actions(make_agent("7"), post_id="99") == []


def test_string_ids_are_followed_where_the_reference_rejected_numpy_integers():
    # the reference follows only an ``int`` target and np.random.choice returns a numpy integer: it never followed
    ctx = make_context(StubLink())
    actions = RuleBasedGenerator(ctx).follow_actions(make_agent("7"), target="some-uuid")
    assert [a.action_type for a in actions] == ["FOLLOW"]
