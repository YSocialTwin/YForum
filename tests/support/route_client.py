"""Adapter from the HTTP API of the reference to the services of YForum (layer 1 of the test strategy).

``RouteClient.request(method, path, payload)`` takes what a client of YServerReddit sends (method, path, JSON body)
and returns ``(status, body)`` shaped like the reference answer, by calling the services of an in-process
``ForumServerCore`` (the same methods a Ray client reaches). It exists so that the golden traces recorded on the
reference and the route tests of the reference run unchanged against YForum.

Identifiers. The traces carry the integer ids of the reference; YForum has UUIDs (D-1). The mapping is the one of
``YForum/legacy_ids.py`` (table label + integer -> UUID):

* requests: an integer (or a string of digits) in an id field is mapped to ``legacy_id(table, n)``; anything else
  (``None``, ``"abc"``, ``"soon"``) is passed unchanged, so that it is refused as it is by the reference;
* the id generator is replaced (``ids.set_table_factory``) by one that gives a new row of a table the UUID of
  ``max(integer id in the table) + 1``, which is what the reference's autoincrement does, deletes included, so the n-th
  row created gets the UUID of integer n;
* responses: every string that decodes as a legacy id is mapped back to its integer; the ids that the reference hides
  (``post_id`` of ``/post``, ...) are removed.

Errors. A service raises ``InvalidRequest(status)``; status 500 stands for the reference's HTML error page (the status
class is what is compared, Q-4); other statuses carry the body the reference sends. A method the route does not accept
answers 405 like Flask does.
"""

import csv
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import text

from YForum import ids
from YForum.legacy_ids import decode_legacy_id, legacy_id
from YForum.YServer.classes import models as m
from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.server import ForumServerCore
from YForum.YServer.services.errors import InvalidRequest

ROOT = Path(__file__).resolve().parents[2]

# request field -> table whose integer ids the field holds
ID_FIELDS = {
    "user_id": "user_mgmt",
    "uid": "user_mgmt",
    "target": "user_mgmt",
    "follower_id": "user_mgmt",
    "post_id": "post",
    "tid": "rounds",
    "round": "rounds",
    "agent_id": "user_mgmt",
    "id_interacted_with": "user_mgmt",
    "id_post": "post",
    "joined_on": "rounds",
    "left_on": "rounds",
    "round_id": "rounds",
    "content_id": "post",
    "fetched_on": "rounds",
    "article_id": "articles",
}
LIST_ID_FIELDS = {"topics": "interests", "interests": "interests"}

# keys that the reference does not send (the id of what was created): removed from the answer
HIDDEN_KEYS = {
    "id": {"/register"},
    "post_id": {"/post"},
    "reaction_id": {"/reaction"},
    "follow_id": {"/follow"},
    "report_id": {"/report"},
}

# path -> (server method, True when an empty body is read as {} instead of failing)
HANDLERS = {
    "/register": ("register_user", False),
    "/get_user": ("get_user", False),
    "/get_user_id": ("get_user_id", False),
    "/user_exists": ("user_exists", False),
    "/update_user": ("update_user", False),
    "/get_user_from_post": ("get_user_from_post", False),
    "/get_username_from_post": ("get_username_from_post", False),
    "/timeline": ("get_timeline", False),
    "/post": ("add_post", False),
    "/comment": ("add_comment", False),
    "/post_thread": ("post_thread", True),
    "/get_thread_tree": ("get_thread_tree", True),
    "/get_thread_root": ("get_thread_root", False),
    "/get_post": ("get_post", False),
    "/reaction": ("add_reaction", False),
    "/report": ("report_post", False),
    "/follow": ("add_follow", False),
    "/followers": ("get_followers", False),
    "/check_follow_relationship": ("check_follow_relationship", False),
    "/get_active_system_messages": ("get_active_system_messages", False),
    "/read": ("read", False),
    "/search": ("search", False),
    "/read_mentions": ("read_mentions", False),
    "/follow_suggestions": ("follow_suggestions", False),
    # F5 (brought forward, Q-29): interests, topics, votes, churn
    "/set_interests": ("set_interests", False),
    "/get_topics": ("get_topics", True),
    "/set_user_interests": ("set_user_interests", False),
    "/get_user_interests": ("get_user_interests", True),
    "/get_post_topics": ("get_post_topics", False),
    "/get_post_topics_name": ("get_post_topics_name", False),
    "/cast_preference": ("cast_preference", False),
    "/churn": ("churn_agents", False),
    # F8
    "/get_user_opinions": ("get_user_opinions", False),
    "/get_users_opinions": ("get_users_opinions", False),
    "/set_user_opinions": ("set_user_opinions", False),
    "/set_user_custom_features": ("set_user_custom_features", False),
    "/get_user_custom_features": ("get_user_custom_features", False),
    "/get_stress_reward": ("get_stress_reward", True),
    "/set_stress_reward_variations": ("set_stress_reward_variations", True),
    # F9
    "/memory/reset": ("memory_reset", True),
    "/memory/event": ("memory_event", True),
    "/memory/social/upsert": ("memory_social_upsert", True),
    "/memory/thread/upsert": ("memory_thread_upsert", True),
    "/memory/community/get": ("memory_community_get", True),
    "/memory/community/update": ("memory_community_update", True),
    "/memory/item/upsert": ("memory_item_upsert", True),
    "/memory/search": ("memory_search", True),
    "/memory/get_context": ("memory_get_context", True),
    "/memory/events_recent": ("memory_events_recent", True),
    "/log/agent_decision": ("log_agent_decision", True),
    # F10
    "/news": ("comment_news", False),
    "/get_article": ("get_article", False),
    "/get_article_by_title": ("get_article_by_title", False),
    "/share": ("share", False),
    "/image_post": ("create_image_post", False),
    "/get_image_post": ("get_image_post", False),
    "/comment_image": ("comment_image", False),
}

# /memory/*: the rounds are the integers of the clock (not round ids); users and posts are rows of the forum
MEMORY_ID_FIELDS = {
    "actor_user_id": "user_mgmt",
    "target_user_id": "user_mgmt",
    "agent_user_id": "user_mgmt",
    "other_user_id": "user_mgmt",
    "last_thread_root_id": "post",
    "thread_root_id": "post",
    "target_post_id": "post",
    "actor_post_id": "post",
    "source_event_id": "memory_interaction_events",
}
MEMORY_LIST_ID_FIELDS = {"participants_top": "user_mgmt"}
# routes that are not services of F3 but that change the state the F3 routes read
SPECIAL = ("/shutdown", "/reset")

# what the clean database of the reference ships: the Admin user (id 1)
ADMIN = dict(
    username="Admin",
    email="admin@ysocial.com",
    password=(
        "pbkdf2:sha256:260000$tjP4Gh0VVkutjhoM$"
        "89a9325724b6fc93c34e00b3e1c5c4be75ed393db48999e37c34dc44a93a6ae7"
    ),
    user_type="user",
    leaning="none",
    age=0,
    recsys_type="default",
    language="en",
    owner="admin",
    frecsys_type="default",
    round_actions=3,
    toxicity="none",
    is_page=0,
    daily_activity_level=1,
)

PRIMARY_KEYS = {"interests": "iid", "voting": "vid"}
ALL_TABLES = tuple(m.Base.metadata.tables)


def route_methods() -> Dict[str, set]:
    """Methods each route accepts, from ``tests/parity/routes.csv``."""
    with (ROOT / "tests" / "parity" / "routes.csv").open(newline="", encoding="utf-8") as handle:
        return {
            row["path"]: set(row["method"].replace("|", " ").split())
            for row in csv.DictReader(handle)
        }


class LegacyIdFactory:
    """``new_id_for`` of the replay: the row after the highest integer id of the table (see the module note)."""

    def __init__(self, engine_provider):
        self.engine_provider = engine_provider

    def highest(self, table: str) -> int:
        pk = PRIMARY_KEYS.get(table, "id")
        highest = 0
        with self.engine_provider().connect() as conn:
            for (value,) in conn.execute(text(f'SELECT "{pk}" FROM "{table}"')):
                decoded = decode_legacy_id(value, (table,))
                if decoded:
                    highest = max(highest, decoded[1])
        return highest

    def __call__(self, table: str) -> str:
        return legacy_id(table, self.highest(table) + 1)

    def many(self, table: str, count: int) -> list:
        """The ids of ``count`` rows written together (the next integers after the highest one stored)."""
        start = self.highest(table) + 1
        return [legacy_id(table, start + i) for i in range(count)]


def _reference_key(key: Any) -> Any:
    """A dictionary key that is a legacy id becomes the integer, as a JSON key (``"12"``): ``/follow_suggestions``."""
    if isinstance(key, str) and len(key) == 36:
        decoded = decode_legacy_id(key, ALL_TABLES)
        if decoded:
            return str(decoded[1])
    return key


def to_reference_ids(value: Any) -> Any:
    """A YForum answer with every legacy id replaced by its integer."""
    if isinstance(value, dict):
        return {_reference_key(key): to_reference_ids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_reference_ids(item) for item in value]
    if value == "-1":  # the sentinel of the reference ("no parent", "not shared")
        return -1
    if isinstance(value, str) and len(value) == 36:
        decoded = decode_legacy_id(value, ALL_TABLES)
        if decoded:
            return decoded[1]
    return value


def to_yforum_id(table: str, value: Any) -> Any:
    """An id of a trace as YForum holds it; values that are not integers are passed on unchanged."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return legacy_id(table, value) if value >= 0 else NO_VALUE if value == -1 else value
    if isinstance(value, str) and value.isdigit():
        return legacy_id(table, int(value))
    return value


_LEGACY_ID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def to_reference_text(value: Any) -> Any:
    """Like ``to_reference_ids`` and also inside strings (the texts and JSON columns of the memory hold ids)."""
    value = to_reference_ids(value)
    if isinstance(value, dict):
        return {k: to_reference_text(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_reference_text(v) for v in value]
    if isinstance(value, str):

        def swap(match):
            decoded = decode_legacy_id(match.group(0), ALL_TABLES)
            return str(decoded[1]) if decoded else match.group(0)

        return _LEGACY_ID_TEXT.sub(swap, value)
    return value


def to_yforum_memory_ids(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    out = dict(payload)
    for field, table in MEMORY_ID_FIELDS.items():
        if field in out:
            out[field] = to_yforum_id(table, out[field])
    if "id" in out:
        out["id"] = to_yforum_id("memory_items", out["id"])
    for field, table in MEMORY_LIST_ID_FIELDS.items():
        if isinstance(out.get(field), list):
            out[field] = [to_yforum_id(table, item) for item in out[field]]
    meta = out.get("metadata")
    if isinstance(meta, dict) and isinstance(meta.get("supporting_event_ids"), list):
        out["metadata"] = dict(
            meta,
            supporting_event_ids=[
                to_yforum_id("memory_interaction_events", i) for i in meta["supporting_event_ids"]
            ],
        )
    return out


def to_yforum_ids(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    out = dict(payload)
    for field, table in ID_FIELDS.items():
        if field in out:
            out[field] = to_yforum_id(table, out[field])
    if isinstance(out.get("opinions"), dict):
        # the keys of the opinions are interest names, or the id of an interest as a string of digits
        out["opinions"] = {
            (to_yforum_id("interests", key) if key.isdigit() else key): value
            for key, value in out["opinions"].items()
        }
    for field, table in LIST_ID_FIELDS.items():
        if isinstance(out.get(field), list):
            out[field] = [to_yforum_id(table, item) for item in out[field]]
    return out


class RouteClient:
    """The reference HTTP API served by an in-process ``ForumServerCore`` on a temporary SQLite database."""

    def __init__(self, folder: Path, seed_admin: bool = True):
        self.folder = Path(folder)
        self.server = ForumServerCore(
            {"type": "sqlite", "sqlite": {"filename": "forum.db"}},
            str(self.folder),
            1,
            "replay",
            60,
            {"seed": 0, "simulation": {"num_slots_per_day": 24}},
        )
        self.methods = route_methods()
        # the traces send round numbers that no ``/update_time`` created: the recommenders count them by their number
        self.server.services.recsys_repo.legacy_round_ids = True
        self.server.services.interest_repo.legacy_round_ids = True
        # the golden traces are the reference: it answers 500 to get_context with other_user_id (DV-12 fixes it by default)
        self.server.services.memory_service.config.extra["memory_reference_get_context_500"] = True
        # ... and /news and /get_article_by_title (found) answer 500 on its clean schema (DV-15)
        self.server.services.news_service.config.extra["news_reference_schema_500"] = True
        self.server.services.news_service.config.extra["news_reference_title_500"] = True
        ids.set_table_factory(LegacyIdFactory(lambda: self.server.database.engine))
        if seed_admin:
            self.seed_admin()

    def close(self) -> None:
        ids.set_table_factory(None)
        self.server.database.close()

    @property
    def engine(self):
        return self.server.database.engine

    def seed_admin(self) -> None:
        """The row the clean database of the reference ships (user 1, ``joined_on`` round 0)."""
        self.server.services.user_repo.add_user({**ADMIN, "joined_on": legacy_id("rounds", 0)})
        with self.engine.begin() as conn:  # the ORM turns an explicit None into the column default
            conn.execute(text("UPDATE user_mgmt SET profession = NULL WHERE username = 'Admin'"))

    def request(
        self, method: str, path: str, payload: Any = None, query: Optional[dict] = None
    ) -> Tuple[int, Any]:
        """``(status, body)``; ``body`` is None for the answers that are an HTML page in the reference."""
        if path not in HANDLERS and path not in SPECIAL:
            raise KeyError(f"{path} is not served by the F3 adapter")
        if method.upper() not in self.methods.get(path, {"POST"}):
            return 405, None
        if path == "/shutdown":
            return self._call(lambda: self.server.shutdown())
        if path == "/reset":
            return self._call(lambda: self.server.reset_experiment(force=True) and {"status": 200})
        name, lenient = HANDLERS[path]
        if payload is None:
            if not lenient:
                return 500, None  # json.loads("") fails in the reference
            payload = {}
        memory = path.startswith("/memory/")
        data = to_yforum_memory_ids(payload) if memory else to_yforum_ids(payload)
        status, body = self._call(lambda: getattr(self.server, name)(data))
        if memory:
            return status, to_reference_text(body)
        return status, self._shape(path, body)

    # routes of later phases that only set up state the F4 routes read (the interests of the users)
    SETUP = ("/set_interests", "/set_user_interests")

    def apply_setup(self, path: str, payload: Any) -> None:
        """Write the rows a setup route of a later phase would write (golden steps ``setup ...``), directly in the tables."""
        from sqlalchemy.orm import Session

        with Session(self.engine) as session:
            if path == "/set_interests" and isinstance(payload, list):
                for name in payload:
                    session.add(m.Interests(iid=ids.new_id_for("interests"), interest=name))
                    session.commit()
            elif path == "/set_user_interests" and isinstance(payload, dict):
                for interest in payload.get("interests") or []:
                    session.add(
                        m.User_interest(
                            id=ids.new_id_for("user_interest"),
                            user_id=to_yforum_id("user_mgmt", payload["user_id"]),
                            interest_id=to_yforum_id("interests", interest),
                            round_id=to_yforum_id("rounds", payload["round"]),
                        )
                    )
                    session.commit()

    def _call(self, call) -> Tuple[int, Any]:
        try:
            return 200, call()
        except InvalidRequest as exc:
            if exc.status >= 500:
                return 500, None
            return exc.status, exc.body if exc.body is not None else {"error": str(exc)}
        except Exception as exc:  # the reference answers 500 to anything it did not foresee
            logging.getLogger("route_client").debug("route failed: %r", exc)
            return 500, None

    @staticmethod
    def _shape(path: str, body: Any) -> Any:
        if isinstance(body, dict):
            body = {k: v for k, v in body.items() if path not in HIDDEN_KEYS.get(k, ())}
        return to_reference_ids(body)

    def dump(self, table: str) -> list:
        """Rows of a table as dicts with legacy ids mapped back to integers (no ``seq``), ordered by ``seq`` or id."""
        pk = PRIMARY_KEYS.get(table, "id")
        order = "seq" if table in m.SEQ_TABLES else pk
        with self.engine.connect() as conn:
            rows = [
                dict(r._mapping)
                for r in conn.execute(text(f'SELECT * FROM "{table}" ORDER BY {order}'))
            ]
        round_numbers = {}
        if table == "recommendations":  # the round row the server made: its number is its seq
            with self.engine.connect() as conn:
                round_numbers = {
                    r.id: r.seq for r in conn.execute(text("SELECT id, seq FROM rounds"))
                }
        for row in rows:
            row.pop("seq", None)
            if table == "recommendations":
                row["round"] = round_numbers.get(row["round"], row["round"])
                # ids joined by "|"
                row["post_ids"] = "|".join(
                    str(to_reference_ids(i)) for i in row["post_ids"].split("|")
                )
        return to_reference_ids(rows)


def payload_of(step: dict) -> Any:
    """The body a step of a golden trace sends (``None`` when it sends none)."""
    return step.get("json")


__all__ = ["RouteClient", "LegacyIdFactory", "payload_of", "to_reference_ids", "to_yforum_ids"]
