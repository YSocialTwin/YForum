"""Direct calls to the language model, in place of the reference's ``autogen_compat`` (AssistantAgent, initiate_chat).

The reference makes every model call as a two-party chat: the *handler* ``initiate_chat``s the *agent* with a message,
the agent answers once with its own system message (the reply is the last message of the transcript) and, when the
handler is allowed an automatic reply, the handler answers the answer. Nothing else happens (no tools, no memory of
earlier chats): a call is ``system message + user message + sampling parameters -> text``. This module keeps that
exact sequence but makes the call directly on a *backend*:

* the system message of a turn is the ``system_message`` of the agent that answers;
* the user message is the message of the chat, or the previous reply for the second turn;
* the sampling parameters are the ``llm_config`` of the agent that answers (temperature, max_tokens, seed, ...).

A backend is any object with ``complete(system=..., user=..., llm_config=...) -> str`` (the stub, the HTTP transport
of ``compat`` for OpenAI-compatible servers and Ollama). Every call can be recorded (``Recorder``): the tests read the
prompts from there. ``AssistantAgent`` keeps the reference's constructor and methods so the code that was written
against it runs unchanged.
"""

import threading
from typing import Any, Dict, List, Optional

_state = threading.local()
_default: Dict[str, Any] = {"backend": None, "recorder": None}


class Recorder(list):
    """The calls made through the backend, in order: ``{"system", "user", "llm_config", "reply"}``."""


def set_backend(backend, recorder: Optional[Recorder] = None) -> None:
    """The backend used by every ``AssistantAgent`` (process-wide, and per thread when ``thread_only`` was used)."""
    _default["backend"] = backend
    _default["recorder"] = recorder


def get_backend():
    backend = getattr(_state, "backend", None) or _default["backend"]
    if backend is None:
        from YForum.YClient.llm.backends import CompatBackend

        backend = _default["backend"] = CompatBackend()
    return backend


def _record(system: str, user: str, llm_config: Dict[str, Any], reply: Any) -> None:
    recorder = _default["recorder"]
    if recorder is not None:
        recorder.append(
            {"system": system, "user": user, "llm_config": dict(llm_config or {}), "reply": reply}
        )


def complete(system: str, user: str, llm_config: Optional[Dict[str, Any]] = None) -> str:
    """One model call: ``system`` + ``user`` with the sampling parameters of ``llm_config``."""
    reply = get_backend().complete(system=system, user=user, llm_config=llm_config or {})
    _record(system, user, llm_config or {}, reply)
    return reply


def converse(
    *,
    handler_system: str,
    agent_system: str,
    message: str,
    llm_config: Optional[Dict[str, Any]] = None,
    handler_replies: int = 0,
) -> List[Dict[str, Any]]:
    """The transcript of ``handler.initiate_chat(agent, message)``: the agent's reply, then the handler's if allowed."""
    transcript = [{"content": complete(agent_system, message, llm_config)}]
    if handler_replies > 0:
        transcript.append(
            {"content": complete(handler_system, transcript[0]["content"], llm_config)}
        )
    return transcript


class AssistantAgent:
    """The reference's agent object: a name, a system message, sampling parameters and ``max_consecutive_auto_reply``."""

    def __init__(
        self,
        name: str,
        llm_config: Optional[dict] = None,
        system_message: str = "",
        max_consecutive_auto_reply: int = 0,
        human_input_mode: Optional[str] = None,
        **_: Any,
    ) -> None:
        self.name = name
        self.llm_config = llm_config or {}
        self.system_message = system_message or ""
        self.max_consecutive_auto_reply = max_consecutive_auto_reply or 0
        self.human_input_mode = human_input_mode
        self.chat_messages: Dict["AssistantAgent", List[Dict[str, Any]]] = {}

    def _generate_reply(self, message: str):
        return complete(self.system_message, message, self.llm_config)

    def initiate_chat(
        self,
        peer_agent: "AssistantAgent",
        message: str,
        silent: bool = True,
        max_round: Optional[int] = None,
        max_turns: Optional[int] = None,
    ) -> None:
        del silent, max_round, max_turns
        transcript: List[Dict[str, Any]] = [{"content": peer_agent._generate_reply(message)}]
        if self.max_consecutive_auto_reply > 0:
            transcript.append({"content": self._generate_reply(transcript[0]["content"])})
        self.chat_messages[peer_agent] = [dict(entry) for entry in transcript]
        peer_agent.chat_messages[self] = [dict(entry) for entry in transcript]

    def last_message(self, peer_agent: "AssistantAgent") -> Optional[Dict[str, Any]]:
        messages = self.chat_messages.get(peer_agent) or []
        return messages[-1] if messages else None

    def reset(self) -> None:
        self.chat_messages = {}


class MultimodalConversableAgent(AssistantAgent):
    """The vision model: the reply is wrapped as ``[{"text": ...}]``, the images are in the message as ``<img url>``."""

    def _generate_reply(self, message: str):
        text = get_backend().vision(
            system=self.system_message, user=message, llm_config=self.llm_config
        )
        _record(self.system_message, message, self.llm_config, text)
        return [{"text": text}]
