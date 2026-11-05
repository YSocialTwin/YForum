"""The route adapter itself: methods, bodies, id mapping, and the coverage of the replay."""

import tempfile

import pytest

from tests.support.golden_replay import GROUPS, f3_paths, replay_group
from tests.support.route_client import (
    HANDLERS,
    LegacyIdFactory,
    RouteClient,
    to_reference_ids,
    to_yforum_ids,
)
from YForum.legacy_ids import legacy_id

pytestmark = pytest.mark.integration


@pytest.fixture
def client(tmp_path):
    c = RouteClient(tmp_path)
    yield c
    c.close()


def test_methods_come_from_routes_csv(client):
    assert client.request("POST", "/timeline", {"user_id": 1})[0] == 405
    assert client.request("GET", "/timeline", {"user_id": 1}) == (200, [])
    assert client.request("GET", "/get_active_system_messages", {"user_id": 1})[0] == 405
    assert client.request("GET", "/shutdown")[0] == 405
    assert client.request("POST", "/shutdown")[0] == 500  # nothing hosts the in-process server
    with pytest.raises(KeyError):
        client.request("POST", "/heartbeat", {})


def test_missing_body_is_500_unless_the_route_reads_it_as_empty(client):
    assert client.request("POST", "/get_user_id", None)[0] == 500
    assert client.request("POST", "/post_thread", None) == (
        200,
        {"status": 400, "error": "Invalid post_id"},
    )


def test_the_first_user_is_admin_and_ids_follow_the_autoincrement(client):
    assert client.request("POST", "/get_user_id", {"username": "Admin"}) == (200, {"id": 1})
    body = {
        "name": "n1",
        "email": "n1@x",
        "password": "p",
        "leaning": "l",
        "age": 1,
        "user_type": "u",
        "oe": "a",
        "co": "a",
        "ex": "a",
        "ag": "a",
        "ne": "a",
        "language": "en",
        "education_level": "e",
        "joined_on": 0,
        "round_actions": 1,
        "owner": "o",
        "gender": "g",
        "nationality": "n",
        "toxicity": "t",
    }
    assert client.request("POST", "/register", body) == (200, {"status": 200})
    assert client.request("POST", "/get_user_id", {"username": "n1"}) == (200, {"id": 2})
    # a row deleted at the end gives its integer back, as SQLite's rowid does
    client.request("POST", "/post", {"user_id": 2, "tweet": "first", "tid": 0})
    client.request(
        "POST",
        "/comment",
        {"user_id": 2, "post_id": 1, "text": "@ghost", "tid": 0, "mentions": ["@ghost"]},
    )
    assert (
        client.request(
            "POST", "/comment", {"user_id": 2, "post_id": 1, "text": "second", "tid": 0}
        )[1]["comment_id"]
        == 2
    )


def test_id_mapping_helpers():
    assert to_yforum_ids(
        {"user_id": 3, "post_id": "4", "tid": None, "topics": [1, "x"], "text": 7}
    ) == {
        "user_id": legacy_id("user_mgmt", 3),
        "post_id": legacy_id("post", 4),
        "tid": None,
        "topics": [legacy_id("interests", 1), "x"],
        "text": 7,
    }
    assert to_reference_ids({"a": [legacy_id("post", 9), "-1", "text"]}) == {"a": [9, -1, "text"]}
    assert to_yforum_ids({"joined_on": -1})["joined_on"] == "-1"


def test_factory_starts_at_one(client):
    assert LegacyIdFactory(lambda: client.engine)("post") == legacy_id("post", 1)


def test_every_f3_route_has_a_normal_and_an_edge_step_replayed():
    seen = {}
    for group in GROUPS:
        with tempfile.TemporaryDirectory(prefix=group) as folder:
            c = RouteClient(folder)
            try:
                for o in replay_group(group, c):
                    if o.outcome != "skipped" and not o.seed:
                        seen.setdefault(o.path, set()).add(o.kind)
            finally:
                c.close()
    # the reference answers /share 403 to every call of a forum experiment (sharing is disabled), so its traces have only
    # edge steps; the normal path (federation or share_enabled) is covered by test_news_service and test_news_differential
    only_edge = {"/share"}
    for path in f3_paths():
        needed = {"edge"} if path in only_edge else {"normal", "edge"}
        assert needed <= seen.get(path, set()), path
    assert set(HANDLERS) <= f3_paths()
