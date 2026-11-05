"""Ported from YClientReddit tests/test_system_message_prompting.py: the active system messages appended to a prompt.

The reference tests build a bare ``Agent`` and call its methods; here the same agent is the mixin of the methods copied from
the reference (``reference_methods.Agent``), so the assertions run unchanged against the code the LLM agent uses.
"""

import pytest

from YForum.YClient.llm_agent.reference_methods import Agent

pytestmark = pytest.mark.unit


def _bare_agent():
    agent = Agent.__new__(Agent)
    agent.user_id = 19
    return agent


def test_append_system_messages_to_prompt_renders_instructions(monkeypatch):
    agent = _bare_agent()
    monkeypatch.setattr(
        agent,
        "_get_active_system_messages",
        lambda tid: [
            {"type": "moderation", "message": "Prefix with MOD NOTICE."},
            {"type": "policy", "message": "Keep it concise."},
        ],
    )

    rendered = agent._append_system_messages_to_prompt(base_prompt="Forum prompt", tid=7)

    assert "Forum prompt" in rendered
    assert "Active system messages addressed to you for this round." in rendered
    assert "[moderation] Prefix with MOD NOTICE." in rendered
    assert "[policy] Keep it concise." in rendered


def test_get_active_system_messages_normalizes_payload(monkeypatch):
    agent = _bare_agent()

    monkeypatch.setattr(
        agent,
        "_post_json_api",
        lambda route, payload: type(
            "Resp",
            (),
            {
                "__dict__": {
                    "_content": b'[{"type":"moderation","message":"Use MOD NOTICE"},{"message":" "}]'
                }
            },
        )(),
        raising=False,  # the mixin has no HTTP method (the LLM agent has ``_post_json_api``)
    )

    messages = agent._get_active_system_messages(9)

    assert messages == [{"type": "moderation", "message": "Use MOD NOTICE"}]


def test_append_system_messages_to_prompt_is_noop_when_no_messages(monkeypatch):
    agent = _bare_agent()
    monkeypatch.setattr(agent, "_get_active_system_messages", lambda tid: [])

    rendered = agent._append_system_messages_to_prompt(base_prompt="Forum prompt", tid=7)

    assert rendered == "Forum prompt"
