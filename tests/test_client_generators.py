"""The rule-based generators: what each action writes, in the order of the reference agent (``fake_base_agent.py``)."""

import hashlib
import random
import re

import pytest

from tests.support.client_stub import StubLink, fixed_choice, make_agent, make_context
from YForum.YClient.generators import ActionGeneratorFactory
from YForum.YClient.generators.rule_based import DEFAULT_GENERATORS

pytestmark = pytest.mark.unit

TOPICS = [
    {"topic": "music", "id": "t-music", "count": 3},
    {"topic": "art", "id": "t-art", "count": 1},
]


def kinds(result):
    return [a.action_type for a in result.actions]


def generate(action, agent, link, seed=1, **context):
    ctx = make_context(link, seed=seed, **context)
    return ActionGeneratorFactory(ctx).get_generator(action).generate(agent)


def test_the_factory_knows_every_forum_action_and_rejects_the_rest():
    factory = ActionGeneratorFactory(make_context(StubLink()))
    assert set(factory.list_actions()) == set(DEFAULT_GENERATORS)
    assert {"post", "comment", "read", "search", "follow", "cast", "reply"} <= set(
        factory.list_actions()
    )
    assert factory.has_generator("POST") and not factory.has_generator("dance")
    with pytest.raises(ValueError):
        factory.get_generator("dance")
    with pytest.raises(ValueError):
        factory.get_generator(None)


def test_post_takes_one_topic_of_the_window_and_sets_the_interest_afterwards():
    link = StubLink(get_user_interests=TOPICS)
    result = generate("post", make_agent(), link)
    assert kinds(result) == ["POST", "SET_INTERESTS"]
    post, interests = result.actions
    assert post.payload["tweet"] == "sample post"
    assert post.payload["topics"] in (["t-music"], ["t-art"])
    assert interests.payload["topics"] in (["music"], ["art"])
    request = link.calls[0][1][0]
    assert (
        request["round_id"] == "r1"
        and request["time_window"] == 336
        and request["n_interests"] == 2
    )


def test_post_topic_follows_the_counts_of_the_window():
    link = StubLink(get_user_interests=TOPICS)
    agent, ctx = make_agent(), make_context(link, seed=3)
    generator = ActionGeneratorFactory(ctx).get_generator("post")
    topics = [generator.generate(agent).actions[0].payload["topics"][0] for _ in range(4000)]
    assert abs(topics.count("t-music") / len(topics) - 0.75) < 0.03  # 3 of 4


def test_a_post_without_interests_has_no_topic_and_no_interest_update():
    result = generate("post", make_agent(), StubLink(get_user_interests=[]))
    assert kinds(result) == ["POST"] and result.actions[0].payload["topics"] == []


def test_comment_comments_then_reacts_and_updates_the_interests_after_each():
    link = StubLink(read=["p1"])
    result = generate("comment", make_agent("u9"), link)
    assert kinds(result)[:2] == ["COMMENT", "SET_INTERESTS"]
    assert kinds(result)[2] in ("LIKE", "DISLIKE") and kinds(result)[3] == "SET_INTERESTS"
    assert len(result.actions) == 4
    comment = result.actions[0]
    assert comment.payload["post_id"] == "p1" and comment.payload["text"] == "comment"
    expected = (
        "fakecmt_" + hashlib.sha1(re.sub(r"\s+", " ", "u9|r1|p1|comment").encode()).hexdigest()[:40]
    )
    assert comment.payload["client_action_id"] == expected
    assert all(a.payload["post_id"] == "p1" for a in result.actions)


def test_nothing_to_read_means_no_action():
    for action in ("comment", "read", "cast"):
        result = generate(action, make_agent(), StubLink(read=[]))
        assert result.actions == [] and result.skipped


def test_read_reacts_with_a_like_or_a_dislike_by_chance():
    seen = set()
    for seed in range(20):
        result = generate("read", make_agent(), StubLink(read=["p1"]), seed=seed)
        assert kinds(result)[1:] == ["SET_INTERESTS"]
        seen.add(kinds(result)[0])
    assert seen == {"LIKE", "DISLIKE"}


def test_read_uses_the_recommender_of_the_agent_and_the_articles_flag_stays_off():
    link = StubLink(read=["p1"])
    generate("read", make_agent("u5"), link)
    method, (body,) = link.calls[0]
    assert (
        method == "read"
        and body["uid"] == "u5"
        and body["mode"] == "rchrono"
        and "articles" not in body
    )


def test_search_comments_on_a_result():
    link = StubLink(search=["p7", "p8"])
    result = generate("search", make_agent("u2"), link)
    assert kinds(result)[0] == "COMMENT" and result.actions[0].payload["post_id"] in ("p7", "p8")
    assert link.calls[0][0] == "search" and link.calls[0][1][0]["uid"] == "u2"


def test_cast_votes_right_left_or_undecided():
    votes = set()
    for seed in range(40):
        result = generate("cast", make_agent(), StubLink(read=["p1"]), seed=seed)
        (action,) = result.actions
        assert action.action_type == "CAST" and action.payload["post_id"] == "p1"
        assert action.payload["content_type"] == "Post"
        votes.add(action.payload["vote"])
    assert votes == {"R", "D", "U"}


def test_follow_needs_the_daily_probability_and_draws_by_the_suggestion_weights():
    agent = make_agent()
    assert generate("follow", agent, StubLink()).skipped == "follow disabled"
    agent.probability_of_daily_follow = 0.1
    link = StubLink(follow_suggestions={"a": 9.0, "b": 1.0})
    ctx = make_context(link, seed=2)
    generator = ActionGeneratorFactory(ctx).get_generator("follow")
    picks = [generator.generate(agent).actions[0].payload["target"] for _ in range(3000)]
    assert set(picks) == {"a", "b"} and abs(picks.count("a") / len(picks) - 0.9) < 0.03
    assert generate("follow", agent, StubLink(follow_suggestions={})).actions == []
    assert generate("follow", agent, StubLink(follow_suggestions={"status": 404})).actions == []


def test_reply_answers_the_open_mention_in_either_answer_shape():
    for answer in (["p3"], {"post_id": "p3"}):
        result = generate("reply", make_agent(), StubLink(read_mentions=answer))
        assert kinds(result)[0] == "COMMENT" and result.actions[0].payload["post_id"] == "p3"
    for answer in ({"status": 404}, [], None):
        assert generate("reply", make_agent(), StubLink(read_mentions=answer)).actions == []


def test_secondary_follow_adds_follow_actions_when_the_probability_is_set():
    link = StubLink(
        read=["p1"], get_username_from_post={"status": 200, "user_id": "peer", "username": "x"}
    )
    agent = make_agent()
    agent.probability_of_secondary_follow = 1.0
    seen = set()
    for seed in range(30):
        seen |= set(kinds(generate("read", agent, link, seed=seed)))
    assert {"FOLLOW", "UNFOLLOW", "LIKE", "DISLIKE"} <= seen


@pytest.mark.parametrize("action", ["share_link", "share_image", "image", "share"])
def test_news_image_and_share_produce_nothing_without_content_and_draw_no_random_number(
    action, monkeypatch
):
    """With no content store (and SHARE off) the F10 generators skip; they never draw from the step's random stream."""
    from YForum.YClient import content_store

    monkeypatch.setattr(content_store, "session", None)
    monkeypatch.setattr(content_store, "engine", None)
    link = StubLink()
    ctx = make_context(link)
    state = ctx.rng.getstate()
    result = ActionGeneratorFactory(ctx).get_generator(action).generate(make_agent())
    assert result.actions == [] and result.skipped
    assert link.calls == [] and ctx.rng.getstate() == state


def test_a_generator_does_not_write_it_only_returns_actions():
    link = StubLink(read=["p1"], get_user_interests=TOPICS)
    for action in ("post", "comment", "read"):
        generate(action, make_agent(), link)
    assert set(link.methods()) <= {"read", "get_user_interests"}


def test_a_left_agent_does_not_act():
    agent = make_agent()
    agent.left_on = "r0"
    assert (
        not ActionGeneratorFactory(make_context(StubLink()))
        .get_generator("post")
        .can_generate(agent)
    )
    assert random.Random(1)  # keeps the import used
