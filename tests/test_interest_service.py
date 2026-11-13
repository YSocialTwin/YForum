"""F5 (Q-29): interests, post topics, votes, churn and the batch routes brought forward from F7/F8."""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.action_processors import ActionContext, ActionRouter
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def world(sqlite_engine):
    forum = MiniForum(sqlite_engine)
    rounds = [forum.round() for _ in range(5)]
    users = [forum.user(f"u{i}") for i in range(3)]
    services = build_services(sqlite_engine, None, logging.getLogger("t"))
    return forum, rounds, users, services


def test_set_interests_inserts_every_name_again_and_lists_in_order(world):
    _, _, _, services = world
    svc = services.interest_service
    svc.set_interests(["a", "b"])
    svc.set_interests(["b", "c"])
    # the reference has no uniqueness on the name: a repeated name is a second row (golden replay, F8)
    assert [t["name"] for t in svc.get_topics()] == ["a", "b", "b", "c"]


def test_user_interests_count_inside_the_window(world):
    _, rounds, users, services = world
    svc = services.interest_service
    svc.set_interests(["a", "b"])
    svc.set_user_interests({"user_id": users[0], "interests": ["a"], "round": rounds[0]})
    svc.set_user_interests({"user_id": users[0], "interests": ["b", "a"], "round": rounds[3]})
    got = svc.get_user_interests(
        {"user_id": users[0], "round_id": rounds[4], "n_interests": 2, "time_window": 10}
    )
    assert [(g["topic"], g["count"]) for g in got] == [("a", 2), ("b", 1)]
    narrow = svc.get_user_interests(
        {"user_id": users[0], "round_id": rounds[4], "n_interests": 2, "time_window": 1}
    )
    assert [(g["topic"], g["count"]) for g in narrow] == [("a", 1), ("b", 1)]


def test_post_topics_fall_back_to_the_thread_root(world):
    forum, rounds, users, services = world
    svc = services.interest_service
    svc.set_interests(["a"])
    topic = svc.get_topics()[0]["id"]
    root = services.post_service.create_post(
        {"user_id": users[0], "tweet": "hello there", "tid": rounds[0], "topics": [topic]}
    )["post_id"]
    # a comment written by the service copies the topics; one written directly does not
    child = forum.post(users[1], rounds[1], parent=root)
    assert svc.get_post_topics({"post_id": child}) == [topic]
    assert svc.get_post_topics_name({"post_id": root}) == ["a"]
    assert svc.record_post_interests(users[1], child, rounds[2]) == 1


def test_churn_removes_the_users_that_posted_longest_ago(world):
    forum, rounds, users, services = world
    forum.post(users[0], rounds[0])
    forum.post(users[1], rounds[1])
    forum.post(users[0], rounds[2])
    out = services.interest_service.churn_agents({"n_users": 1, "left_on": rounds[4]})
    assert list(out["removed"]) == [users[1]]
    again = services.interest_service.churn_agents({"n_users": 5, "left_on": rounds[4]})
    assert list(again["removed"]) == [users[0]]
    assert (
        services.interest_service.churn_agents(
            {"user_id": "00000000-0000-0000-0000-000000000000", "left_on": rounds[4]}
        )["status"]
        == 404
    )


def test_cast_and_interest_actions_go_through_the_router(world):
    forum, rounds, users, services = world
    svc = services.interest_service
    svc.set_interests(["a"])
    topic = svc.get_topics()[0]["id"]
    post = services.post_service.create_post(
        {"user_id": users[0], "tweet": "hello there", "tid": rounds[0], "topics": [topic]}
    )["post_id"]
    router = ActionRouter(services, logging.getLogger("t"))
    ctx = ActionContext(current_round_id=rounds[1], day=0, slot=1)
    ok = router.route(
        {"agent_id": users[1], "action_type": "CAST", "payload": {"post_id": post, "vote": "R"}},
        ctx,
    )
    assert ok.success
    ok = router.route(
        {"agent_id": users[1], "action_type": "SET_INTERESTS", "payload": {"post_id": post}}, ctx
    )
    assert ok.success
    got = svc.get_user_interests(
        {"user_id": users[1], "round_id": rounds[1], "n_interests": 1, "time_window": 5}
    )
    assert got[0]["count"] == 1
    bad = router.route({"agent_id": users[1], "action_type": "CAST", "payload": {}}, ctx)
    assert not bad.success


def test_bad_requests(world):
    _, rounds, users, services = world
    with pytest.raises(InvalidRequest):
        services.interest_service.set_user_interests(
            {"user_id": "nope", "interests": ["a"], "round": rounds[0]}
        )
