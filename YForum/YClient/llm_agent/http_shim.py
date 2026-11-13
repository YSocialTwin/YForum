"""The ``post``/``get`` the reference agent calls, answered by the server link instead of HTTP.

The reference agent talks to the server with ``requests.post(f"{base_url}/<route>", data=json)``. The call sites of the
reference (``select_action``, ``post``, ``comment`` ...) are copied verbatim (``reference_methods.py``), so what they
call has to exist with the same shape. Here:

* a **read** route (``get_post``, ``post_thread``, ``get_thread_tree``, ``get_user_interests`` ...) is a method of the
  server with the same name; the answer is wrapped in a response object with ``status_code`` and ``_content``;
* a **write** route (``/post``, ``/comment``, ``/reaction``, ``/follow``, ``/report``, ``/set_user_interests``,
  ``/cast_preference``) does not reach the server: it appends an ``ActionDTO`` to the list the generator returns, and the
  round executor sends the batch (the same path as the rule-based agent, so ``apply_actions`` stays the only writer);
* a route the server does not have answers 404 with an empty list, which the reference code treats as "nothing
  there";
* ``/news`` answers the id of the article before the server has written it: the id is derived from the feed and the
  link (``article_id_for``) and travels in the action, so the server names the article with it (F10, DV-17).

One generator call at a time is bound (``bind``): the client is single-threaded inside an actor.
"""

import json
import random
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from YForum.YClient.classes.ray_models import ActionDTO


class Response:
    """What ``requests`` returns, as far as the reference reads it."""

    def __init__(self, content: Any, status_code: int = 200):
        self.status_code = status_code
        self._content = json.dumps(content, default=str).encode("utf-8")

    @property
    def text(self) -> str:
        return self._content.decode("utf-8")

    def json(self) -> Any:
        return json.loads(self._content.decode("utf-8"))


class Binding:
    """The link, the actions collected so far, the agent and the random source of the call in progress."""

    def __init__(
        self, link, agent, rng: random.Random, round_id: str = "", clock: int = 0, reciprocal=None
    ):
        self.link = link
        self.agent = agent
        self.rng = rng
        # the reference passes the round as an integer (``tid``) and does arithmetic on it (reply cooldown); the agent
        # gets the ``clock``, and a read that names the round gets the server's own round id (a string)
        self.round_id = round_id
        self.clock = clock
        self.reciprocal = reciprocal
        self.actions: List[ActionDTO] = []
        self.unavailable: Dict[str, int] = {}


_current: Optional[Binding] = None


@contextmanager
def bind(binding: Binding):
    global _current
    previous = _current
    _current = binding
    try:
        yield binding
    finally:
        _current = previous


def current() -> Binding:
    if _current is None:
        raise RuntimeError("no server link bound: the LLM agent runs inside a generator call")
    return _current


def current_rng() -> random.Random:
    return current().rng


def route_of(url: str) -> str:
    """The route a URL names: its last segment, or the whole path of ``/memory/...`` and ``/log/...`` (F9)."""
    text = str(url).rstrip("/")
    for prefix in ("/memory/", "/log/"):
        position = text.find(prefix)
        if position >= 0:
            return text[position + 1 :]
    return text.rsplit("/", 1)[-1]


# F9: the memory writes and the decision log are collected as actions like the other writes
MEMORY_WRITE_ROUTES = (
    "memory/reset",
    "memory/event",
    "memory/social/upsert",
    "memory/thread/upsert",
    "memory/community/update",
    "memory/item/upsert",
)


ARTICLE_NAMESPACE = uuid.UUID("0b2f6a0e-3d1b-5a51-9a36-6f0e2f4c7a10")
TOPIC_NAMESPACE = uuid.UUID("5d0c6a52-7a3e-5c1b-9f0d-2b8e41c3a9d7")


def topic_id_for(name: Any) -> str:
    """The id a founded community gets: derived from its name (case-insensitive), so the batched client can name it
    in the ``POST`` that follows and two agents founding the same name in a slot found one community.
    """
    return str(uuid.uuid5(TOPIC_NAMESPACE, " ".join(str(name).lower().split())))


def article_id_for(rss: Any, link: Any) -> str:
    """The id an article gets on the server: derived from its feed and link, so the batched client can name it."""
    return str(uuid.uuid5(ARTICLE_NAMESPACE, f"{rss}|{link}"))


def _dto(action_type: str, **payload: Any) -> ActionDTO:
    return ActionDTO(agent_id=current().agent.user_id, action_type=action_type, payload=payload)


def _write(route: str, body: Dict[str, Any]) -> Optional[Response]:
    """The write routes: the action is collected, the answer is the success the reference expects."""
    binding = current()
    if route == "post":
        # federation (F11): where the agent chose to cross-post the post; the keys are absent without a federation
        crosspost = {k: body[k] for k in ("crosspost", "crosspost_to") if k in body}
        binding.actions.append(
            _dto(
                "POST",
                tweet=body.get("tweet"),
                emotions=body.get("emotions"),
                hashtags=body.get("hashtags"),
                mentions=body.get("mentions"),
                topics=body.get("topics"),
                **crosspost,
            )
        )
        return Response({"status": 200})
    if route == "comment":
        binding.actions.append(
            _dto(
                "COMMENT",
                post_id=body.get("post_id"),
                text=body.get("text"),
                emotions=body.get("emotions"),
                hashtags=body.get("hashtags"),
                mentions=body.get("mentions"),
                client_action_id=body.get("client_action_id"),
            )
        )
        return Response({"status": 200, "deduped": False})
    if route == "reaction":
        kind = "LIKE" if str(body.get("type")).lower() == "like" else "DISLIKE"
        binding.actions.append(_dto(kind, post_id=body.get("post_id")))
        return Response({"status": 200})
    if route == "follow":
        kind = "UNFOLLOW" if str(body.get("action")).lower() == "unfollow" else "FOLLOW"
        binding.actions.append(_dto(kind, target=str(body.get("target"))))
        return Response({"status": 200})
    if route == "report":
        binding.actions.append(_dto("REPORT", post_id=body.get("post_id"), type=body.get("type")))
        return Response({"status": 200})
    if route == "create_topic":
        topic_id = topic_id_for(body.get("name"))
        binding.actions.append(
            _dto(
                "CREATE_TOPIC",
                name=body.get("name"),
                topic_id=topic_id,
                max_topics=body.get("max_topics"),
            )
        )
        return Response({"status": 200, "id": topic_id, "name": body.get("name"), "created": True})
    if route == "crosspost_thread":
        binding.actions.append(
            _dto("CROSSPOST", topic_id=body.get("topic_id"), text=body.get("text"))
        )
        return Response({"status": 200})
    if route == "set_user_interests":
        binding.actions.append(_dto("SET_INTERESTS", topics=list(body.get("interests") or [])))
        return Response({"status": 200})
    if route == "set_user_opinions":
        binding.actions.append(
            _dto(
                "SET_OPINIONS",
                opinions=dict(body.get("opinions") or {}),
                id_interacted_with=body.get("id_interacted_with", -1),
                id_post=body.get("id_post", -1),
                stubborn_topics=list(body.get("stubborn_topics") or []),
            )
        )
        return Response({"status": 200})
    if route == "set_stress_reward_variations":
        binding.actions.append(
            _dto(
                "STRESS_VARIATION",
                user_id=str(body.get("user_id")),
                variations=list(body.get("variations") or []),
                action=body.get("action"),
            )
        )
        return Response({"status": 200, "written": len(body.get("variations") or [])})
    if route in MEMORY_WRITE_ROUTES:
        # the answer is the success the reference reads; the counters it would carry (``interaction_event_count`` ...)
        # are absent, and the agent then counts its own events (tests/parity/deviations.md, DV-14)
        binding.actions.append(_dto("MEMORY_WRITE", route=route, body=dict(body)))
        return Response({"status": 200})
    if route == "log/agent_decision":
        binding.actions.append(_dto("DECISION_LOG", body=body))
        return Response({"status": 200})
    if route == "churn":
        binding.actions.append(_dto("CHURN"))
        return Response({"status": 200})
    if route == "news":
        article_id = article_id_for(body.get("rss"), body.get("link"))
        binding.actions.append(_dto("NEWS", **{**body, "article_id": article_id}))
        return Response({"status": 200, "article_id": article_id})
    if route == "image_post":
        binding.actions.append(_dto("IMAGE_POST", **body))
        return Response({"status": 200})
    if route == "comment_image":
        binding.actions.append(_dto("COMMENT_IMAGE", **body))
        return Response({"status": 200})
    if route == "share":
        binding.actions.append(_dto("SHARE", **body))
        return Response({"status": 200})
    if route == "cast_preference":
        binding.actions.append(
            _dto(
                "CAST",
                post_id=body.get("post_id"),
                vote=body.get("vote"),
                content_type=body.get("content_type", "Post"),
            )
        )
        return Response({"status": 200})
    return None


WRITE_ROUTES = (
    "post",
    "comment",
    "reaction",
    "follow",
    "report",
    "set_user_interests",
    "create_topic",
    "crosspost_thread",
    "cast_preference",
    "set_user_opinions",
    "set_stress_reward_variations",
    "churn",
    "log/agent_decision",
    "news",
    "image_post",
    "comment_image",
    "share",
) + MEMORY_WRITE_ROUTES


def post(url: str, headers: Any = None, data: Any = None, **kwargs: Any) -> Response:
    route = route_of(url)
    body = json.loads(data) if isinstance(data, (str, bytes)) and data else (data or {})
    if route in WRITE_ROUTES:
        return _write(route, body)  # type: ignore[return-value]
    binding = current()
    if isinstance(body, dict) and not route.startswith(
        "memory/"
    ):  # the memory counts rounds as integers
        for key in ("round_id", "tid", "round"):
            if key in body and str(body[key]) == str(binding.clock) and binding.round_id:
                body = dict(body, **{key: binding.round_id})
    try:
        answer = binding.link.call(route.replace("/", "_"), body)
    except AttributeError:
        # a route the server does not serve yet: the reference code reads an empty answer as "nothing"
        binding.unavailable[route] = binding.unavailable.get(route, 0) + 1
        return Response([], 404)
    return Response(answer)


get = post
