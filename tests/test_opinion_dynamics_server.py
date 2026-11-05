"""F8: the server side of opinions, custom features, stress/reward and churn.

Ported from YServerReddit tests/test_opinion_dynamics.py and tests/test_stress_reward_routes.py (scenarios and
expected values unchanged; the services are called directly with UUID ids instead of the Flask test client).
"""

import logging

import pytest
from sqlalchemy import text

from tests.support.mini_forum import MiniForum
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


def _world(engine, stress=False):
    forum = MiniForum(engine)
    rounds = [forum.round() for _ in range(5)]
    users = [forum.user(f"u{i}") for i in range(3)]
    config = ServiceConfig(stress_reward_enabled=stress)
    return forum, rounds, users, build_services(engine, config, logging.getLogger("t"))


@pytest.fixture
def world(sqlite_engine):
    return _world(sqlite_engine)


@pytest.fixture
def stress_world(sqlite_engine):
    return _world(sqlite_engine, stress=True)


def _opinions(user, rnd, opinions, **extra):
    return {
        "user_id": user,
        "round": rnd,
        "opinions": opinions,
        "id_interacted_with": -1,
        "id_post": -1,
        **extra,
    }


def test_set_and_get_user_opinions_returns_latest_per_topic(world):
    _, rounds, users, s = world
    s.interest_service.set_interests(["climate", "economy"])
    s.opinion_service.set_user_opinions(
        _opinions(users[0], rounds[0], {"climate": 0.25, "economy": -0.4})
    )
    s.opinion_service.set_user_opinions(_opinions(users[0], rounds[1], {"climate": 0.6}))
    body = s.opinion_service.get_user_opinions({"user_id": users[0]})
    topics = {t["name"]: t["id"] for t in s.interest_service.get_topics()}
    assert body["climate"][0] == pytest.approx(0.6) and body["climate"][1] == topics["climate"]
    assert body["economy"][0] == pytest.approx(-0.4) and body["economy"][1] == topics["economy"]


def test_get_users_opinions_returns_latest_followed_user_opinions(world):
    forum, rounds, users, s = world
    forum.follow(users[0], users[1])
    s.opinion_service.set_user_opinions(
        _opinions(users[1], rounds[0], {"federation": 0.2}, id_interacted_with=users[0])
    )
    s.opinion_service.set_user_opinions(
        _opinions(users[1], rounds[1], {"federation": 0.8}, id_interacted_with=users[0])
    )
    got = s.opinion_service.get_users_opinions({"user_id": users[0], "topic": "federation"})
    assert got == [pytest.approx(0.8)]


def test_stubborn_opinions_keep_the_first_value(world, sqlite_engine):
    _, rounds, users, s = world
    s.opinion_service.set_user_opinions(
        _opinions(users[0], rounds[0], {"climate": 0.25}, stubborn_topics=["climate"])
    )
    s.opinion_service.set_user_opinions(_opinions(users[0], rounds[1], {"climate": 0.8}))
    with sqlite_engine.connect() as conn:
        rows = conn.execute(text("SELECT opinion, stubborn FROM agent_opinion")).fetchall()
    assert [(round(r[0], 3), r[1]) for r in rows][-1] == (0.25, 1)
    assert s.opinion_service.get_user_opinions({"user_id": users[0]})["climate"][
        0
    ] == pytest.approx(0.25)


def test_user_custom_features_round_trip(world):
    _, _, users, s = world
    s.opinion_service.set_user_custom_features(
        {"user_id": users[0], "custom_features": {"Class": "Mage", "Guild": "North"}}
    )
    body = s.opinion_service.get_user_custom_features({"user_id": users[0]})
    assert {item["key"]: item["value"] for item in body} == {"Class": "Mage", "Guild": "North"}


def test_unknown_user_is_refused_by_the_opinion_routes(world):
    _, rounds, _, s = world
    with pytest.raises(InvalidRequest):
        s.opinion_service.set_user_opinions(_opinions("no-such-user", rounds[0], {"a": 0.1}))


def _stress_rows(engine, user, kind):
    with engine.connect() as conn:
        return {
            (r[0], r[1])
            for r in conn.execute(
                text("SELECT variable, value FROM stress_reward WHERE uid = :u AND type = :t"),
                {"u": user, "t": kind},
            )
        }


def test_set_and_get_stress_reward_roundtrip(stress_world, sqlite_engine):
    _, rounds, users, s = stress_world
    user = users[0]
    with sqlite_engine.begin() as conn:
        for variable, value in (("stress", 0.2), ("reward", 0.4)):
            conn.execute(
                text(
                    "INSERT INTO stress_reward (id, uid, variable, value, type, tid) "
                    "VALUES (:i, :u, :v, :x, 'aggregate', :t)"
                ),
                {"i": f"seed-{variable}", "u": user, "v": variable, "x": value, "t": rounds[0]},
            )
    out = s.stress_reward_service.set_stress_reward_variations(
        {
            "user_id": user,
            "tid": rounds[1],
            "action": "reaction:like",
            "variations": [
                {"variable": "stress", "value": 0.1},
                {"variable": "reward", "value": -0.05},
            ],
        }
    )
    assert out["written"] == 2
    got = s.stress_reward_service.get_stress_reward({"user_id": user, "tid": rounds[2]})
    assert got["stress"] == pytest.approx(0.3) and got["reward"] == pytest.approx(0.35)
    aggregates = _stress_rows(sqlite_engine, user, "aggregate")
    assert any(v == "stress" and x == pytest.approx(0.3) for v, x in aggregates)
    assert any(v == "reward" and x == pytest.approx(0.35) for v, x in aggregates)
    variations = _stress_rows(sqlite_engine, user, "variation")
    assert ("stress", 0.1) in variations and ("reward", -0.05) in variations


def test_stress_reward_is_neutral_and_writes_nothing_when_off(world):
    _, rounds, users, s = world
    got = s.stress_reward_service.get_stress_reward({"user_id": users[0], "tid": rounds[1]})
    assert got["stress"] == 0.0 and got["reward"] == 0.0
    out = s.stress_reward_service.set_stress_reward_variations(
        {
            "user_id": users[0],
            "tid": rounds[1],
            "variations": [{"variable": "stress", "value": 0.1}],
        }
    )
    assert out["written"] == 0


def test_invalid_variations_are_skipped_as_the_reference_does(stress_world):
    _, rounds, users, s = stress_world
    for bad in ({"variable": "mood", "value": 0.1}, {"variable": "stress", "value": 1.5}):
        out = s.stress_reward_service.set_stress_reward_variations(
            {"user_id": users[0], "tid": rounds[0], "variations": [bad]}
        )
        assert out["written"] == 0


def test_churn_route_accepts_explicit_user_id(world, sqlite_engine):
    _, rounds, users, s = world
    out = s.interest_service.churn_agents({"user_id": users[0], "left_on": rounds[3]})
    assert out["status"] == 200 and str(users[0]) in [str(x) for x in out["removed"]]
    with sqlite_engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT left_on FROM user_mgmt WHERE id = :u"), {"u": users[0]}
            ).scalar()
            == rounds[3]
        )
