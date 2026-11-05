"""Ported from YClientReddit tests/test_opinion_dynamics.py: the agent opinion hooks against a faked server."""

import json

import pytest

from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent import reference_methods as base_agent_module
from YForum.YClient.llm_agent.agent import LLMClientAgent

pytestmark = pytest.mark.unit


class Agent(LLMClientAgent):
    """The agent with plain attributes, as the reference tests build it without a profile."""

    user_id = None
    name = None


def _patch_post(monkeypatch, fake):
    """The reference tests patch the module-level ``post``; here the agent reaches the server through the shim."""
    monkeypatch.setattr(base_agent_module, "post", fake)
    monkeypatch.setattr(http_shim, "post", fake)


def _bare_agent():
    ag = Agent.__new__(Agent)
    ag.user_id = 7
    ag.name = "tester"
    ag.is_page = 0
    ag.interests = ["topic a", "topic b"]
    ag.opinions = {}
    ag.opinions_enabled = True
    ag.opinion_dynamics = {
        "enabled": True,
        "model_name": "bounded_confidence",
        "parameters": {
            "epsilon": 0.5,
            "mu": 0.5,
            "theta": 0.1,
            "cold_start": "neutral",
        },
    }
    ag.base_url = "http://example.test"
    ag.joined_on = 1
    ag.stubborn_topics = set()
    ag.custom_features = {}
    return ag


def test_seed_initial_opinions_if_needed_uses_server_api(monkeypatch):
    ag = _bare_agent()
    ag.opinions = {"topic a": 0.8, "topic b": 0.2}

    calls = []

    class _Resp:
        def __init__(self, payload):
            self.__dict__["_content"] = json.dumps(payload).encode("utf-8")

    def _fake_post(url, headers=None, data=None):
        payload = json.loads(data)
        calls.append((url, payload))
        if url.endswith("/get_user_opinions"):
            return _Resp({})
        if url.endswith("/set_user_opinions"):
            return _Resp({"status": 200})
        raise AssertionError(url)

    _patch_post(monkeypatch, _fake_post)
    ag._seed_initial_opinions_if_needed()

    assert calls[0][0].endswith("/get_user_opinions")
    assert calls[1][0].endswith("/set_user_opinions")
    assert calls[1][1] == {
        "user_id": 7,
        "opinions": {"topic a": 0.8, "topic b": 0.2},
        "round": 1,
        "id_interacted_with": -1,
        "id_post": -1,
        "stubborn_topics": [],
    }


def test_new_opinions_updates_with_bounded_confidence_via_server_api(monkeypatch):
    ag = _bare_agent()
    ag.opinions = {"topic a": 0.2}
    ag.get_username_from_post = lambda post_id: (2, "author")

    writes = []

    class _Resp:
        def __init__(self, payload):
            self.__dict__["_content"] = json.dumps(payload).encode("utf-8")

    def _fake_post(url, headers=None, data=None):
        payload = json.loads(data)
        if url.endswith("/get_post_topics_name"):
            return _Resp(["topic a"])
        if url.endswith("/get_user_opinions"):
            if payload["user_id"] == 2:
                return _Resp({"topic a": [0.6, 1]})
            return _Resp({})
        if url.endswith("/set_user_opinions"):
            writes.append(payload)
            return _Resp({"status": 200})
        raise AssertionError(url)

    _patch_post(monkeypatch, _fake_post)
    ag.new_opinions(post_id=99, tid=5, text="reply")

    assert round(ag.opinions["topic a"], 3) == 0.4
    assert writes == [
        {
            "user_id": 7,
            "opinions": {"topic a": 0.4},
            "round": 5,
            "id_interacted_with": 2,
            "id_post": 99,
            "stubborn_topics": [],
        }
    ]


def test_new_opinions_keeps_value_when_author_outside_confidence_bound(monkeypatch):
    ag = _bare_agent()
    ag.opinions = {"topic a": 0.2}
    ag.get_username_from_post = lambda post_id: (2, "author")

    class _Resp:
        def __init__(self, payload):
            self.__dict__["_content"] = json.dumps(payload).encode("utf-8")

    writes = []

    def _fake_post(url, headers=None, data=None):
        payload = json.loads(data)
        if url.endswith("/get_post_topics_name"):
            return _Resp(["topic a"])
        if url.endswith("/get_user_opinions"):
            if payload["user_id"] == 2:
                return _Resp({"topic a": [0.95, 1]})
            return _Resp({})
        if url.endswith("/set_user_opinions"):
            writes.append(payload)
            return _Resp({"status": 200})
        raise AssertionError(url)

    _patch_post(monkeypatch, _fake_post)
    ag.new_opinions(post_id=99, tid=5, text="reply")

    assert round(ag.opinions["topic a"], 3) == 0.1
    assert writes == [
        {
            "user_id": 7,
            "opinions": {"topic a": 0.1},
            "round": 5,
            "id_interacted_with": 2,
            "id_post": 99,
            "stubborn_topics": [],
        }
    ]


def test_seed_initial_opinions_includes_stubborn_topics(monkeypatch):
    ag = _bare_agent()
    ag.opinions = {"topic a": 0.8, "topic b": 0.2}
    ag.stubborn_topics = {"topic a"}

    calls = []

    class _Resp:
        def __init__(self, payload):
            self.__dict__["_content"] = json.dumps(payload).encode("utf-8")

    def _fake_post(url, headers=None, data=None):
        payload = json.loads(data)
        calls.append((url, payload))
        if url.endswith("/get_user_opinions"):
            return _Resp({})
        if url.endswith("/set_user_opinions"):
            return _Resp({"status": 200})
        raise AssertionError(url)

    _patch_post(monkeypatch, _fake_post)
    ag._seed_initial_opinions_if_needed()

    assert calls[1][1]["stubborn_topics"] == ["topic a"]


def test_new_opinions_skips_stubborn_topics(monkeypatch):
    ag = _bare_agent()
    ag.opinions = {"topic a": 0.2}
    ag.stubborn_topics = {"topic a"}
    ag.get_username_from_post = lambda post_id: (2, "author")

    writes = []

    class _Resp:
        def __init__(self, payload):
            self.__dict__["_content"] = json.dumps(payload).encode("utf-8")

    def _fake_post(url, headers=None, data=None):
        payload = json.loads(data)
        if url.endswith("/get_post_topics_name"):
            return _Resp(["topic a"])
        if url.endswith("/get_user_opinions"):
            if payload["user_id"] == 2:
                return _Resp({"topic a": [0.6, 1]})
            return _Resp({})
        if url.endswith("/set_user_opinions"):
            writes.append(payload)
            return _Resp({"status": 200})
        raise AssertionError(url)

    _patch_post(monkeypatch, _fake_post)
    ag.new_opinions(post_id=99, tid=5, text="reply")

    assert ag.opinions["topic a"] == 0.2
    assert writes == []
