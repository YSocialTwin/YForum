"""Server side of the human participants (F11): the account of a person and the actions a person may take.

A person acts on the forum only through the gateway (``YForum/YGateway``), and the gateway only reaches the server
through the four methods of this class. The checks are made twice on purpose: the gateway refuses what is malformed
and slows down who sends too much; here, whatever the caller is, the server

* serves only accounts with ``user_type == "human"``;
* keeps from each action only the fields a person may set (``HUMAN_ACTION_FIELDS``): everything else (the author, the
  round, the hashtags, the mentions and emotions that the server computes, the fields reserved to agents) is dropped
  before the action reaches the processor;
* carries the action out with the same ``ActionRouter`` processors an agent goes through, so a person and an agent who
  do the same thing leave the same rows (the author is the account of the person and nothing else).
"""

import hashlib
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from YForum.YServer.classes.models import User_mgmt
from YForum.YServer.services.errors import InvalidRequest

# the fields a person may set on each action type (the key is the protocol token of the action)
HUMAN_ACTION_FIELDS = {
    "POST": frozenset({"tweet", "topics", "crosspost", "crosspost_to"}),
    "COMMENT": frozenset({"post_id", "text"}),
    "LIKE": frozenset({"post_id"}),
    "DISLIKE": frozenset({"post_id"}),
    "FOLLOW": frozenset({"target"}),
    "UNFOLLOW": frozenset({"target"}),
    "REPORT": frozenset({"post_id", "type"}),
}
HUMAN_REPORT_TYPES = ("offensive", "toxic")
ACCOUNT_FIELDS = (
    "language",
    "leaning",
    "age",
    "gender",
    "nationality",
    "education_level",
    "profession",
)
DEFAULT_MAX_TEXT = 4000
DEFAULT_MAX_ACTIONS = 20
HUMAN_PREFIX = "human:"


def _refuse(status: int, error: str) -> Dict[str, Any]:
    return {"ok": False, "status": status, "error": error}


class HumanAccess:
    """The ``human_*`` methods of ``ForumServerCore`` (plain data in and out; they never raise)."""

    def __init__(self, core):
        self.core = core
        section = core.simulation_config.get("human") or {}
        limits = section.get("limits") or {}
        self.enabled = bool(section.get("enabled", False))
        self.max_text = int(limits.get("max_text_chars", DEFAULT_MAX_TEXT))
        self.max_actions = int(limits.get("max_actions_per_request", DEFAULT_MAX_ACTIONS))
        self.max_humans = int(section.get("max_humans", 200))

    # ------------------------------------------------------------------ accounts
    def _users(self):
        return self.core.services.user_service

    def _human(self, user_id: Any):
        """The stored account when ``user_id`` is a person's, else ``None``."""
        if not isinstance(user_id, str) or not user_id:
            return None
        user = self._users().repo.get_user(user_id)
        if user is None or user.get("user_type") != "human":
            return None
        return user

    def lookup(self, username: Any, email: Any) -> Dict[str, Any]:
        """``{"status": 200, "id", "username", "user_type"}`` of the account named by both fields, 404 if none."""
        if self._guard():
            return self._guard()
        if not isinstance(username, str) or not isinstance(email, str):
            return _refuse(400, "invalid request")
        user = self._users().repo.find_user(username=username, email=email)
        if user is None:
            return _refuse(404, "unknown account")
        return {
            "ok": True,
            "status": 200,
            "id": user["id"],
            "username": user["username"],
            "user_type": user["user_type"],
        }

    def register(self, key: Any, account: Any) -> Dict[str, Any]:
        """Create the account of a person (idempotent: the same username and email give the same account).

        ``key`` is the identity the front end gives the person (the id of the user of YWeb): ``human:<id>`` is
        their federation identity when the federation is on. The password is derived and never used to log in:
        YWeb does that. The account is always a ``human``; nothing of ``account`` but the profile fields is read.
        """
        if self._guard():
            return self._guard()
        if not isinstance(key, str) or not key or not isinstance(account, dict):
            return _refuse(400, "invalid request")
        username, email = account.get("username"), account.get("email")
        if not isinstance(username, str) or not isinstance(email, str) or not username or not email:
            return _refuse(400, "invalid request")
        if len(username) > 15 or len(email) > 50:
            return _refuse(400, "username or email too long")
        users = self._users()
        existing = users.repo.find_user(username=username, email=email)
        if existing is not None:
            if existing.get("user_type") != "human":
                return _refuse(409, "the username belongs to an agent")
            return self._bound(existing["id"], key, created=False)
        if users.repo.find_user(username=username) is not None:
            return _refuse(409, "the username is already taken")
        with Session(self.core.engine) as session:
            humans = session.scalar(
                select(func.count()).select_from(User_mgmt).where(User_mgmt.user_type == "human")
            )
        if humans >= self.max_humans:
            return _refuse(403, "too many human accounts")
        try:
            age = int(account.get("age") or 0)
        except (TypeError, ValueError):
            return _refuse(400, "invalid request")
        payload = {
            "name": username,
            "email": email,
            "password": hashlib.sha256(f"{key}:{username}".encode()).hexdigest()[:40],
            "leaning": str(account.get("leaning") or "neutral")[:10],
            "age": age,
            "user_type": "human",
            "oe": "",
            "co": "",
            "ex": "",
            "ag": "",
            "ne": "",
            "language": str(account.get("language") or "en")[:10],
            "education_level": str(account.get("education_level") or "")[:10],
            "joined_on": self.core.current_round_id,
            "round_actions": 0,
            "owner": "human",
            "gender": str(account.get("gender") or "")[:10],
            "nationality": str(account.get("nationality") or "")[:15],
            "toxicity": "no",
            "profession": str(account.get("profession") or "")[:50],
            "daily_activity_level": 1,
        }
        try:
            answer = users.register(payload)
        except InvalidRequest as exc:
            return _refuse(400, str(exc))
        if not isinstance(answer, dict) or answer.get("status") != 200 or not answer.get("id"):
            return _refuse(502, "the server refused the registration")
        return self._bound(answer["id"], key, created=True)

    def _bound(self, user_id: str, key: str, created: bool) -> Dict[str, Any]:
        """Give the account its federation identity ``human:<key>`` (only when the federation is on)."""
        adapter = self.core._federation_adapter
        if adapter is not None:
            identity = key if key.startswith(HUMAN_PREFIX) else HUMAN_PREFIX + key
            if adapter.register_human(user_id, identity) != "ok":
                return _refuse(409, "the federation identity belongs to another account")
        return {"ok": True, "status": 200, "account_id": user_id, "created": created}

    def state(self, user_id: Any) -> Dict[str, Any]:
        """The account and the round the experiment is in."""
        if self._guard():
            return self._guard()
        user = self._human(user_id)
        if user is None:
            return _refuse(403, "not an account of a person")
        round_id = self.core.current_round_id
        info = self.core.get_round_info(round_id) if round_id else None
        return {
            "ok": True,
            "status": 200,
            "account_id": user["id"],
            "username": user["username"],
            "round": {"id": round_id, "day": self.core.day, "slot": self.core.slot, **(info or {})},
        }

    # ------------------------------------------------------------------ actions
    def _guard(self):
        if not self.enabled:
            return _refuse(403, "human participation is disabled")
        return None

    def _topics(self) -> List[str]:
        return [row["id"] for row in self.core.services.interest_service.get_topics()]

    def _clean(self, action_type: str, raw: Dict[str, Any]) -> Dict[str, Any]:
        """The payload a person may send: only the allowed fields, each checked; ``ValueError`` when one is wrong."""
        payload = {k: v for k, v in raw.items() if k in HUMAN_ACTION_FIELDS[action_type]}
        for key in ("tweet", "text"):
            if key in payload:
                text = payload[key]
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"{key} is required")
                if len(text) > self.max_text:
                    raise ValueError(f"text longer than {self.max_text} characters")
                payload[key] = text.strip()
        for key in ("post_id", "target"):
            if key in payload and (not isinstance(payload[key], str) or not payload[key]):
                raise ValueError(f"{key} must be an id")
        required = {
            "POST": ("tweet",),
            "COMMENT": ("post_id", "text"),
            "REPORT": ("post_id", "type"),
        }
        required = required.get(action_type) or (
            ("target",) if action_type in ("FOLLOW", "UNFOLLOW") else ("post_id",)
        )
        for key in required:
            if key not in payload:
                raise ValueError(f"{key} is required")
        if action_type == "REPORT" and payload.get("type") not in HUMAN_REPORT_TYPES:
            raise ValueError("type must be offensive or toxic")
        if action_type == "POST":
            topics = payload.get("topics") or []
            if (
                not isinstance(topics, list)
                or len(topics) > 1
                or any(t not in self._topics() for t in topics)
            ):
                raise ValueError("unknown community")
            payload["topics"] = list(topics)
            targets = payload.get("crosspost_to")
            if targets is not None:
                payload["crosspost_to"] = self._targets(targets, payload["tweet"])
            if not payload.get("crosspost_to"):
                payload.pop("crosspost", None)
                payload.pop("crosspost_to", None)
            else:
                payload["crosspost"] = True
        return payload

    def _targets(self, raw: Any, text: str) -> List[dict]:
        """``[{"member", "text"}]`` of the cross-posts the person chose; a missing text is the text of the post."""
        if not isinstance(raw, list):
            raise ValueError("crosspost_to must be a list")
        out, seen = [], set()
        for item in raw:
            member = item.get("member") if isinstance(item, dict) else None
            if not isinstance(member, str) or not member:
                raise ValueError("crosspost_to needs a member")
            if member in seen:
                continue
            seen.add(member)
            body = item.get("text")
            body = body if isinstance(body, str) and body.strip() else text
            if len(body) > self.max_text:
                raise ValueError(f"text longer than {self.max_text} characters")
            out.append({"member": member, "text": body.strip()})
        return out

    def apply(self, user_id: Any, actions: Any) -> Dict[str, Any]:
        """Carry out the actions of a person, in order. ``actions`` is ``[{"action_type", "payload"}]``.

        The author of every action is ``user_id``, which must be an account of a person; an action that is not
        allowed, or whose fields are wrong, is refused alone and the others go on.
        """
        if self._guard():
            return self._guard()
        user = self._human(user_id)
        if user is None:
            return _refuse(403, "not an account of a person")
        if not isinstance(actions, list) or not 1 <= len(actions) <= self.max_actions:
            return _refuse(400, f"expected 1 to {self.max_actions} actions")
        results = []
        for item in actions:
            kind = item.get("action_type") if isinstance(item, dict) else None
            if not isinstance(kind, str) or kind not in HUMAN_ACTION_FIELDS:
                results.append(
                    {"action_type": kind, "ok": False, "status": 400, "error": "unknown action"}
                )
                continue
            raw = item.get("payload")
            try:
                payload = self._clean(kind, raw if isinstance(raw, dict) else {})
            except (ValueError, TypeError, KeyError) as exc:
                results.append({"action_type": kind, "ok": False, "status": 400, "error": str(exc)})
                continue
            done = self.core.apply_actions(
                "human-gateway",
                [{"agent_id": user["id"], "action_type": kind, "payload": payload}],
            )[0]
            row = {
                "action_type": kind,
                "ok": bool(done.success),
                "status": 200 if done.success else 400,
            }
            if done.success:
                row.update(
                    {
                        k: v
                        for k, v in (done.metadata or {}).items()
                        if k in ("post_id", "comment_id", "deduped")
                    }
                )
            else:
                row["error"] = done.error or "refused"
            results.append(row)
        return {"ok": all(r["ok"] for r in results), "status": 200, "results": results}
