"""Opt-in community actions: an agent founds a thematic community and cross-posts a thread to a related one.

Server side (service and batched actions) and client side (``communities``, the shim, the agent methods).
"""

import json
import logging
from types import SimpleNamespace

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YClient import communities
from YForum.YClient.llm_agent import http_shim, reference_methods
from YForum.YServer.action_processors import ActionContext, ActionRouter
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def world(sqlite_engine):
    forum = MiniForum(sqlite_engine)
    rounds = [forum.round() for _ in range(3)]
    users = [forum.user(f"u{i}") for i in range(2)]
    services = build_services(sqlite_engine, None, logging.getLogger("t"))
    return rounds, users, services


def _topics(services):
    return {t["name"]: t["id"] for t in services.interest_service.get_topics()}


def test_create_topic_makes_the_community_and_returns_the_existing_one(world):
    rounds, users, services = world
    svc = services.interest_service
    made = svc.create_topic({"user_id": users[0], "name": "Retro Gaming", "tid": rounds[0]})
    assert made["created"] is True and made["name"] == "Retro Gaming"
    again = svc.create_topic({"user_id": users[1], "name": "retro gaming", "tid": rounds[0]})
    assert again["created"] is False and again["id"] == made["id"]
    assert len(svc.get_topics()) == 1


def test_create_topic_refuses_bad_names_unknown_users_and_the_cap(world):
    rounds, users, services = world
    svc = services.interest_service
    for payload, status in (
        ({"user_id": users[0], "name": "x", "tid": rounds[0]}, 400),
        (
            {"user_id": "00000000-0000-0000-0000-000000000000", "name": "valid", "tid": rounds[0]},
            404,
        ),
    ):
        with pytest.raises(InvalidRequest) as err:
            svc.create_topic(payload)
        assert err.value.status == status
    svc.create_topic({"user_id": users[0], "name": "first", "tid": rounds[0], "max_topics": 1})
    with pytest.raises(InvalidRequest) as err:
        svc.create_topic({"user_id": users[0], "name": "second", "tid": rounds[0], "max_topics": 1})
    assert err.value.status == 409


def test_crosspost_adds_a_share_in_the_second_community_once(world):
    rounds, users, services = world
    svc = services.interest_service
    linux = svc.create_topic({"user_id": users[0], "name": "linux", "tid": rounds[0]})["id"]
    windows = svc.create_topic({"user_id": users[0], "name": "windows", "tid": rounds[0]})["id"]
    root = services.post_service.create_post(
        {"user_id": users[0], "tweet": "TITLE: kernel\n\nbody", "tid": rounds[0], "topics": [linux]}
    )["post_id"]
    out = svc.crosspost_thread(
        {"user_id": users[0], "post_id": root, "topic_id": windows, "text": "x", "tid": rounds[0]}
    )
    assert out["deduped"] is False
    shared = services.post_repo.get_post(out["id"])
    assert shared["shared_from"] == root
    assert services.post_repo.get_post_topic_ids(out["id"]) == [windows]
    again = svc.crosspost_thread(
        {"user_id": users[0], "post_id": root, "topic_id": windows, "text": "x", "tid": rounds[0]}
    )
    assert again["deduped"] is True and again["id"] == out["id"]
    with pytest.raises(InvalidRequest) as err:  # already in that community
        svc.crosspost_thread(
            {"user_id": users[0], "post_id": root, "topic_id": linux, "text": "x", "tid": rounds[0]}
        )
    assert err.value.status == 409


def test_batched_actions_found_the_topic_then_post_then_crosspost(world):
    rounds, users, services = world
    router = ActionRouter(services)
    context = ActionContext(current_round_id=rounds[1], day=0, slot=1)
    existing = services.interest_service.create_topic(
        {"user_id": users[1], "name": "windows", "tid": rounds[0]}
    )["id"]
    new_id = http_shim.topic_id_for("Retro Gaming")
    assert new_id == http_shim.topic_id_for("  retro   gaming ")
    actions = [
        {
            "agent_id": users[0],
            "action_type": "CREATE_TOPIC",
            "payload": {"name": "Retro Gaming", "topic_id": new_id},
        },
        {
            "agent_id": users[0],
            "action_type": "POST",
            "payload": {"tweet": "TITLE: nes\n\nI love it", "topics": [new_id]},
        },
        {
            "agent_id": users[0],
            "action_type": "CROSSPOST",
            "payload": {"topic_id": existing, "text": "TITLE: nes\n\nI love it"},
        },
    ]
    results = [router.route(a, context) for a in actions]
    assert all(r.success for r in results), [r.error for r in results]
    assert _topics(services)["Retro Gaming"] == new_id
    assert (
        services.post_repo.get_post(results[2].new_ids[0])["shared_from"] == results[1].new_ids[0]
    )


def test_the_shim_collects_the_actions_and_names_the_topic():
    binding = http_shim.Binding(link=None, agent=SimpleNamespace(user_id="u"), rng=None)
    with http_shim.bind(binding):
        answer = http_shim.post("/create_topic", data=json.dumps({"name": "Retro Gaming"})).json()
        http_shim.post("/crosspost_thread", data=json.dumps({"topic_id": "t", "text": "x"}))
    assert answer["id"] == http_shim.topic_id_for("Retro Gaming")
    assert [a.action_type for a in binding.actions] == ["CREATE_TOPIC", "CROSSPOST"]


def test_the_client_section_is_off_by_default_and_read_from_the_config():
    communities.install({})
    assert not communities.creation_enabled() and not communities.crosspost_enabled()
    communities.install(
        {"communities": {"crosspost": {"enabled": True, "probability": 1, "max_per_post": 2}}}
    )
    assert communities.crosspost_enabled() and communities.max_per_post() == 2
    communities.install({})


def test_the_agent_founds_and_crossposts_with_the_model_choices(monkeypatch):
    communities.install(
        {
            "communities": {
                "creation": {"enabled": True, "probability": 1},
                "crosspost": {"enabled": True, "probability": 1},
            }
        }
    )
    try:
        calls = []

        def fake_post(url, headers=None, data=None, **kw):
            calls.append((url.rsplit("/", 1)[-1], json.loads(data)))
            body = {"status": 200, "id": "tid-new", "name": "Retro Gaming"}
            return http_shim.Response(body)

        topics = [{"id": "t1", "name": "windows"}]
        monkeypatch.setattr(reference_methods, "post", fake_post)
        monkeypatch.setattr(
            reference_methods,
            "get",
            lambda *a, **k: http_shim.Response(topics),
        )
        replies = iter(["Retro Gaming", "windows"])
        agent = SimpleNamespace(name="a", user_id="u", base_url="http://x", interests=["games"])
        cls = reference_methods.RedditAgent if hasattr(reference_methods, "RedditAgent") else None
        target = cls or next(
            c
            for c in vars(reference_methods).values()
            if isinstance(c, type) and hasattr(c, "_community_found")
        )
        for name in ("_community_found", "_community_crosspost", "_community_list"):
            setattr(agent, name, getattr(target, name).__get__(agent))
        agent._community_profile = lambda: ""
        agent._community_ask = lambda prompt: next(replies)
        assert agent._community_found("r", ["games"]) == (["Retro Gaming"], ["tid-new"])
        assert agent._community_crosspost("TITLE: x\n\nbody", ["Retro Gaming"], "r")
        assert [c[0] for c in calls] == ["create_topic", "crosspost_thread"]
        assert "post_id" not in calls[1][1] and calls[1][1]["topic_id"] == "t1"
    finally:
        communities.install({})
