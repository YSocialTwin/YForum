"""Helpers of the language-model agent tests: a configuration with the deterministic stub and an agent built by hand."""

import json
import random
from pathlib import Path
from typing import Any, Dict

from tests.support.client_stub import StubLink, client_config
from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import AgentProfile
from YForum.YClient.generators import ActionContext
from YForum.YClient.llm import direct
from YForum.YClient.llm.stub import StubBackend
from YForum.YClient.llm_agent.agent import LLMClientAgent
from YForum.YClient.recsys import AgentRecsys
from YForum.YClient.recsys.content import ReverseChrono
from YForum.YClient.recsys.follow import FollowRecSys

PROMPTS = Path(__file__).resolve().parents[2] / "YForum" / "YClient" / "data" / "prompts.json"


def llm_client_config(**overrides: Any) -> Dict[str, Any]:
    """A validated configuration of language-model agents answered by the stub (emotion annotation off, as the baselines)."""
    base: Dict[str, Any] = {
        "mode": "llm",
        "agents": {"llm_agents": ["stubmodel"]},
        "simulation": {"starting_agents": 30, "emotion_annotation": False},
        "llm": {"backend": "stub", "record_calls": True},
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **value}
        else:
            base[key] = value
    return client_config(**base)


def prompts() -> Dict[str, str]:
    return json.loads(PROMPTS.read_text(encoding="utf-8"))


def make_llm_agent(
    user_id: str = "u1", name: str = "agent_one", config: Dict[str, Any] = None, **profile: Any
) -> LLMClientAgent:
    data = dict(
        name=name,
        email=f"{name}@x.org",
        user_id=user_id,
        interests=["gardening", "chess"],
        round_actions=2,
        user_type="stubmodel",
        age=33,
        leaning="Independent",
        gender="female",
        nationality="American",
        education_level="master",
        profession="nurse",
        toxicity="no",
        oe="high",
        co="low",
        ex="high",
        ag="low",
        ne="high",
    )
    data.update(profile)
    config = config or llm_client_config()
    return LLMClientAgent(
        AgentProfile(**data),
        AgentRecsys(user_id, ReverseChrono(), FollowRecSys()),
        config,
        prompts(),
    )


def stub(replies=None, record: bool = True):
    """Install a stub backend; returns the recorder of the calls."""
    recorder = direct.Recorder() if record else None
    direct.set_backend(StubBackend(replies=replies), recorder)
    return recorder


def llm_context(link: Any, seed: int = 1, round_id: str = "r1", clock: int = 10, **extra: Any):
    return ActionContext(
        link=link, rng=random.Random(seed), round_id=round_id, clock=clock, **extra
    )


__all__ = [
    "ClientAgent",
    "StubLink",
    "llm_client_config",
    "llm_context",
    "make_llm_agent",
    "prompts",
    "stub",
]
