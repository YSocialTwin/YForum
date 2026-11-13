"""Opinions and custom features of the agents (F8): ``/get_user_opinions``, ``/get_users_opinions``, ``/set_user_opinions``,
``/set_user_custom_features`` and ``/get_user_custom_features`` of YServerReddit, with the identifiers of D-1.

The opinion dynamics themselves run on the client (``YClient/opinion_dynamics``); the server only stores and serves what
they produce (the table ``agent_opinion``). The answers keep the reference's shapes; where the reference answers with an
integer id (``[opinion, topic_id]``) YForum answers with the UUID of the interest.
"""

from typing import Any, Dict, List

from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.opinion_dynamics.opinion_handler import OpinionHandler
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest


def normalize_custom_features(raw) -> List[Dict[str, str]]:
    normalized = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            feature_key = str(key or "").strip()
            if not feature_key:
                continue
            normalized.append(
                {
                    "feature_type": "custom",
                    "key": feature_key,
                    "value": "" if value is None else str(value),
                }
            )
        return normalized
    if not isinstance(raw, list):
        return normalized
    for item in raw:
        if not isinstance(item, dict):
            continue
        feature_key = str(item.get("key") or "").strip()
        if not feature_key:
            continue
        normalized.append(
            {
                "feature_type": str(item.get("feature_type") or "custom").strip() or "custom",
                "key": feature_key,
                "value": "" if item.get("value") is None else str(item.get("value")),
            }
        )
    return normalized


def normalize_stubborn_topics(raw) -> set:
    if isinstance(raw, dict):
        return {str(t).strip() for t, flag in raw.items() if str(t).strip() and bool(flag)}
    if isinstance(raw, (list, tuple, set)):
        return {str(t).strip() for t in raw if str(t).strip()}
    return set()


class OpinionService:
    def __init__(self, services):
        self.repo = services.opinion_repo
        self.interests = services.interest_repo
        self.handler = OpinionHandler(services.opinion_repo)

    def get_user_opinions(self, data: Dict[str, Any]) -> Dict[str, List[Any]]:
        """``{interest name: [opinion, interest id]}`` with the latest opinion of the user on each topic."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        out: Dict[str, List[Any]] = {}
        for topic_id, rows in self.repo.latest_opinions_of(user_id).items():
            name = self.repo.interest_by_id(topic_id)
            if name is not None:
                out[name] = [rows[-1]["opinion"], topic_id]
        return out

    def get_users_opinions(self, data: Dict[str, Any]) -> List[float]:
        """The latest opinions on ``topic`` of the users the reference reads as followed (``follower_id`` of the rows of ``user_id``)."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        topic = str(require_key(data, "topic"))
        interest = self.repo.interest_by_name(topic)
        if interest is None:
            return []
        return self.handler.get_neighbors_opinions(user_id, interest["iid"])

    def _resolve_topic(self, key: Any) -> str:
        if isinstance(key, str) and is_id(key) and self.repo.interest_by_id(key) is not None:
            return key
        return self.interests.ensure_interest(str(key))

    def _reference(self, value: Any, field: str) -> str:
        if value is None or value == -1 or value == NO_VALUE:
            return NO_VALUE
        if not is_id(value):
            raise InvalidRequest(f"{field} must be an identifier", 400)
        return value

    def set_user_opinions(self, data: Dict[str, Any]) -> Dict[str, Any]:
        agent_id = require_id(require_key(data, "user_id"), "user_id")
        opinions = data.get("opinions", {})
        round_id = require_id(require_key(data, "round"), "round")
        with_whom = self._reference(data.get("id_interacted_with", NO_VALUE), "id_interacted_with")
        post = self._reference(data.get("id_post", NO_VALUE), "id_post")
        stubborn_topics = normalize_stubborn_topics(data.get("stubborn_topics"))
        try:
            rows = []
            for key, value in opinions.items():
                topic_id = self._resolve_topic(key)
                latest = self.handler.latest_rows(agent_id, topic_id)
                is_stubborn = bool(latest[-1]["stubborn"]) if latest else False
                name = self.repo.interest_by_id(topic_id)
                if name and name in stubborn_topics:
                    is_stubborn = True
                stored = (
                    float(latest[-1]["opinion"])
                    if latest and bool(latest[-1]["stubborn"])
                    else float(value)
                )
                rows.append(
                    {
                        "agent_id": agent_id,
                        "tid": round_id,
                        "topic_id": topic_id,
                        "id_interacted_with": with_whom,
                        "id_post": post,
                        "opinion": stored,
                        "stubborn": 1 if is_stubborn else 0,
                    }
                )
            self.repo.add_opinions(rows)
        except InvalidRequest:
            raise
        except Exception as exc:  # the reference answers 400 with the text of the exception
            raise InvalidRequest(str(exc), 400, body={"status": 400, "error": str(exc)}) from exc
        return {"status": 200}

    def set_user_custom_features(self, data: Dict[str, Any]) -> Dict[str, Any]:
        user_id = require_id(require_key(data, "user_id"), "user_id")
        features = normalize_custom_features(data.get("custom_features"))
        if not self.repo.user_exists(user_id):
            # the reference writes the rows of a user that does not exist (SQLite does not enforce the key): DV-10
            raise InvalidRequest(
                "user not found", 400, body={"status": 400, "error": "user not found"}
            )
        try:
            self.repo.replace_custom_features(user_id, features)
        except Exception as exc:
            raise InvalidRequest(str(exc), 400, body={"status": 400, "error": str(exc)}) from exc
        return {"status": 200}

    def get_user_custom_features(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        user_id = require_id(require_key(data, "user_id"), "user_id")
        return self.repo.custom_features(user_id)
