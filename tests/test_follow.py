"""FollowService, FollowProcessor, UnfollowProcessor (routes /follow, /followers, /check_follow_relationship).

Ported: YServerReddit tests/test_follow_relationship_route.py::test_check_follow_relationship_returns_latest_edge_state
(see test_latest_edge_decides_the_relationship); the other cases are the golden traces of s30_misc.
"""

import logging

import pytest
from sqlalchemy import text

from tests.test_post_service import TID, user_payload
from YForum.legacy_ids import legacy_id
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YServer.action_processors.base_processor import ActionContext
from YForum.YServer.action_processors.follow_processor import FollowProcessor
from YForum.YServer.action_processors.unfollow_processor import UnfollowProcessor
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def env(sqlite_engine):
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    users = {
        n: services.user_service.register(user_payload(n))["id"] for n in ("alice", "bob", "carol")
    }
    return services, users


def follow(services, users, a, b, action="follow", tid=TID):
    return services.follow_service.add_follow(
        {"user_id": users[a], "target": users[b], "action": action, "tid": tid}
    )


def edges(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT user_id, follower_id, action FROM follow ORDER BY seq")).all()


def test_edge_is_stored_as_the_reference_stores_it(env, sqlite_engine):
    services, users = env
    assert follow(services, users, "alice", "bob")["status"] == 200
    assert edges(sqlite_engine) == [(users["alice"], users["bob"], "follow")]


def test_only_state_changes_are_written(env, sqlite_engine):
    services, users = env
    follow(services, users, "alice", "alice")  # oneself
    follow(services, users, "alice", "bob", "unfollow")  # nothing to unfollow
    follow(services, users, "alice", "bob")
    follow(services, users, "alice", "bob")  # twice in a row
    follow(services, users, "alice", "bob", "unfollow")
    follow(services, users, "alice", "carol", "mute")  # any other word is stored
    assert [e[2] for e in edges(sqlite_engine)] == ["follow", "unfollow", "mute"]


def test_follow_errors_are_500(env):
    services, users = env
    ghost = legacy_id("user_mgmt", 999)
    bad = [
        {"user_id": ghost, "target": users["bob"], "action": "follow", "tid": TID},
        {"user_id": users["alice"], "target": ghost, "action": "follow", "tid": TID},
        {"user_id": users["alice"], "target": users["bob"], "tid": TID},
        {"user_id": users["alice"], "target": users["bob"], "action": "follow", "tid": "soon"},
    ]
    for data in bad:
        with pytest.raises(InvalidRequest) as info:
            services.follow_service.add_follow(data)
        assert info.value.status == 500


def test_latest_edge_decides_the_relationship(env):
    """Port of test_check_follow_relationship_returns_latest_edge_state."""
    services, users = env
    follow(services, users, "alice", "bob", "follow", legacy_id("rounds", 1))
    follow(services, users, "alice", "bob", "unfollow", legacy_id("rounds", 2))
    # the reference test stores (follower_id=alice, user_id=bob): the route asks with the same pair
    answer = services.follow_service.check_follow_relationship(
        {"follower_id": users["bob"], "user_id": users["alice"]}
    )
    assert answer == {"status": 200, "is_following": False}
    follow(services, users, "alice", "bob", "follow", legacy_id("rounds", 3))
    assert services.follow_service.check_follow_relationship(
        {"follower_id": users["bob"], "user_id": users["alice"]}
    )["is_following"]
    # unknown pairs are not following; a value that is not an id is 500
    unknown = {"follower_id": legacy_id("user_mgmt", 999), "user_id": legacy_id("user_mgmt", 998)}
    assert services.follow_service.check_follow_relationship(unknown)["is_following"] is False
    for bad in ({"follower_id": users["bob"], "user_id": "a"}, {"user_id": users["alice"]}):
        with pytest.raises(InvalidRequest):
            services.follow_service.check_follow_relationship(bad)


def test_followers_keeps_the_username_quirk(env):
    services, users = env
    follow(services, users, "alice", "bob", tid=legacy_id("rounds", 5))
    follow(services, users, "alice", "carol", tid=legacy_id("rounds", 6))
    listed = services.follow_service.followers({"user_id": users["alice"]})
    assert listed == [
        {"user_id": users["bob"], "username": "alice", "since": legacy_id("rounds", 5)},
        {"user_id": users["carol"], "username": "alice", "since": legacy_id("rounds", 6)},
    ]
    assert services.follow_service.followers({"user_id": users["carol"]}) == []
    for bad in ({"user_id": legacy_id("user_mgmt", 999)}, {}):
        with pytest.raises(InvalidRequest):
            services.follow_service.followers(bad)


def test_processors(env, sqlite_engine):
    services, users = env
    context = ActionContext(current_round_id=TID, day=1, slot=1)
    result = FollowProcessor(services).process(
        ActionDTO(users["alice"], "FOLLOW", {"target": users["bob"]}), context
    )
    assert result.success and len(result.new_ids) == 1
    unfollow = UnfollowProcessor(services).process(
        ActionDTO(users["alice"], "UNFOLLOW", {"target": users["bob"]}), context
    )
    assert unfollow.success and [e[2] for e in edges(sqlite_engine)] == ["follow", "unfollow"]
    noop = FollowProcessor(services).process(
        ActionDTO(users["alice"], "FOLLOW", {"target": users["alice"]}), context
    )
    assert noop.success and noop.new_ids == []
    assert (
        not FollowProcessor(services)
        .process(
            ActionDTO(users["alice"], "FOLLOW", {"target": legacy_id("user_mgmt", 9)}), context
        )
        .success
    )
    assert not FollowProcessor(services).validate(ActionDTO(users["alice"], "FOLLOW", {}))
