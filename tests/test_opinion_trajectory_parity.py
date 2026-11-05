"""G8 (layer 6): the opinion trajectory of an agent is the one of the reference agent.

The reference agent is loaded as its own test does (stubbing the packages it imports); both agents then receive the
same scripted sequence of interactions (a peer opinion on a topic, seen in a reply) against a faked server, and the
opinions they hold and the writes they send after every interaction must coincide. Models: bounded confidence with
several (epsilon, mu, theta, cold_start) and stubborn topics.
"""

import importlib.util
import json
import random
from pathlib import Path

import numpy as np
import pytest

from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent import reference_methods as yf_module
from YForum.YClient.llm_agent.agent import LLMClientAgent

REFERENCE_TEST = (
    Path(__file__).resolve().parents[2] / "YClientReddit/tests/test_opinion_dynamics.py"
)

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(not REFERENCE_TEST.exists(), reason="the reference checkout is not present"),
]


class YForumAgent(LLMClientAgent):
    user_id = None
    name = None


@pytest.fixture(scope="module")
def reference():
    try:
        spec = importlib.util.spec_from_file_location("ref_opinion_test_module", REFERENCE_TEST)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:  # the reference cannot be loaded here
        pytest.skip(f"the reference agent cannot be loaded: {exc}")
    finally:
        pass  # the module keeps its own stubs and restores the packages it replaced
    return module


class _Resp:
    def __init__(self, payload):
        self.__dict__["_content"] = json.dumps(payload).encode("utf-8")


def _server(peer, writes):
    def fake(url, headers=None, data=None):
        payload = json.loads(data)
        if url.endswith("/get_post_topics_name"):
            return _Resp(["t"])
        if url.endswith("/get_user_opinions"):
            return _Resp({"t": [peer["value"], 1]} if payload["user_id"] == 2 else {})
        if url.endswith("/set_user_opinions"):
            writes.append(payload)
            return _Resp({"status": 200})
        raise AssertionError(url)

    return fake


def _agent(cls, params, stubborn, start):
    ag = cls.__new__(cls)
    ag.user_id = 7
    ag.name = "t"
    ag.is_page = 0
    ag.interests = ["t"]
    ag.opinions = {} if start is None else {"t": start}
    ag.opinions_enabled = True
    ag.opinion_dynamics = {
        "enabled": True,
        "model_name": "bounded_confidence",
        "parameters": params,
    }
    ag.base_url = "http://example.test"
    ag.joined_on = 1
    ag.stubborn_topics = {"t"} if stubborn else set()
    ag.custom_features = {}
    ag.get_username_from_post = lambda post_id: (2, "author")
    return ag


CASES = [
    ({"epsilon": 0.5, "mu": 0.5, "theta": 0.1, "cold_start": "neutral"}, False, 0.2),
    ({"epsilon": 0.25, "mu": 0.3, "theta": 0.0, "cold_start": "author"}, False, None),
    ({"epsilon": 0.4, "mu": 1.0, "theta": 0.05, "cold_start": "inherited"}, False, 0.9),
    ({"epsilon": 0.5, "mu": 0.5, "theta": 0.1, "cold_start": "neutral"}, True, 0.2),
]


@pytest.mark.parametrize("params,stubborn,start", CASES)
def test_the_opinion_trajectory_is_the_reference_one(
    reference, monkeypatch, params, stubborn, start
):
    rng = random.Random(8)
    peers = [round(rng.random(), 3) for _ in range(40)]
    runs = {}
    for tag, cls, module in (
        ("ref", reference.Agent, reference.base_agent_module),
        ("yf", YForumAgent, yf_module),
    ):
        peer, writes = {"value": 0.0}, []
        monkeypatch.setattr(module, "post", _server(peer, writes))
        if module is yf_module:
            monkeypatch.setattr(http_shim, "post", _server(peer, writes))
        random.seed(123)  # the agent draws from the global streams when an opinion is missing
        np.random.seed(123)
        agent, trajectory = _agent(cls, params, stubborn, start), []
        for tick, value in enumerate(peers, start=1):
            peer["value"] = value
            agent.new_opinions(post_id=99, tid=tick, text="reply")
            trajectory.append(dict(agent.opinions))
        runs[tag] = (
            trajectory,
            [(w["round"], w["opinions"], w["stubborn_topics"]) for w in writes],
        )
    assert runs["yf"][0] == runs["ref"][0]
    assert runs["yf"][1] == runs["ref"][1]
    assert len(runs["ref"][0]) == 40


# ---- stress/reward --------------------------------------------------------------------------------------------------


class _Reply:
    def __init__(self, payload):
        body = json.dumps(payload)
        self.__dict__["_content"] = body.encode("utf-8")
        self.text = body
        self.status_code = 200

    def json(self):
        return json.loads(self.text)


def _stress_server(book):
    """The state of the server as the routes keep it: the variations of every user, summed up to the round, clamped."""

    def fake(url, headers=None, data=None, **kwargs):
        payload = json.loads(data)
        if url.endswith("/set_stress_reward_variations"):
            for v in payload["variations"]:
                book.setdefault(payload["user_id"], []).append(
                    (payload["tid"], v["variable"], v["value"])
                )
            return _Reply({"status": 200, "written": len(payload["variations"])})
        if url.endswith("/get_stress_reward"):
            user = int(payload.get("agent_id", payload.get("user_id")))
            end = int(payload["tid"])
            out = {"status": 200}
            for variable in ("stress", "reward"):
                total = sum(
                    value
                    for tid, name, value in book.get(user, [])
                    if name == variable and tid <= end
                )
                out[variable] = max(0.0, min(1.0, total))
            return _Reply(out)
        raise AssertionError(url)

    return fake


def _stress_agent(cls, user_id, system_class):
    ag = cls.__new__(cls)
    ag.user_id = user_id
    ag.name = "t"
    ag.base_url = "http://example.test"
    ag.stress_reward_enabled = True
    ag.stress_reward_settings = {"enabled": True, "backward_rounds": 24}
    ag.stress_reward_system = system_class({"churn": {"enabled": True}})
    ag.current_stress_reward = {"stress": 0.0, "reward": 0.0}
    ag._stress_reward_last_tid = None
    ag.get_username_from_post = lambda post_id: (post_id, "peer")
    ag._annotate_stress_reward_text = lambda *a, **k: {
        "tone": "hostile",
        "directness": 0.7,
        "support_strength": 0.0,
    }
    return ag


def test_the_stress_reward_trajectory_is_the_reference_one(reference, monkeypatch):
    from YForum.YClient.stress_reward import update_system as yf_us

    ref_update = (
        reference.base_agent_module.StressRewardSystem.compute_current_stress_reward.__globals__
    )
    rng = random.Random(5)
    script = [
        (rng.choice((1, 2, 3)), rng.choice(("like", "dislike", "comment", "share")), tick)
        for tick in range(1, 61)
    ]
    runs = {}
    for tag, cls, module, update_globals in (
        ("ref", reference.Agent, reference.base_agent_module, ref_update),
        ("yf", YForumAgent, yf_module, yf_us.__dict__),
    ):
        book = {}
        fake = _stress_server(book)
        monkeypatch.setitem(update_globals, "post", fake)
        monkeypatch.setattr(module, "post", fake)
        if module is yf_module:
            monkeypatch.setattr(http_shim, "post", fake)
        system_class = module.StressRewardSystem
        agent, trajectory = _stress_agent(cls, 9, system_class), []
        for target, kind, tick in script:
            if kind in ("like", "dislike"):
                agent._apply_stress_reward_reaction(target, kind, tick)
            elif kind == "comment":
                agent._apply_stress_reward_comment(target, "text", tick)
            else:
                agent._apply_stress_reward_share(target, "text", tick)
            state = {
                u: agent.refresh_stress_reward_state(tick, force=True, user_id=u) for u in (1, 2, 3)
            }
            trajectory.append(state)
        runs[tag] = (trajectory, book)
    assert runs["yf"][1] == runs["ref"][1] and runs["ref"][1]
    assert runs["yf"][0] == runs["ref"][0]
