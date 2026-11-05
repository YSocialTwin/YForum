# Provenance: adapted from YServerReddit y_server/gateway/core.py (commit efc237a); the call to the server follows YDating YDating/YGateway/core.py (commit 7279981).
# Changes: ``call(method, *args)`` reaches the methods of the server (``human_*`` and ``get_topics``) instead of HTTP routes: the server applies the actions through the processors of the agents and checks them again; ids are UUID strings (D-1); the actions are protocol actions (POST, COMMENT, LIKE, DISLIKE, FOLLOW, UNFOLLOW, REPORT) with the fields the server accepts from a person; the account is created by the server (``human_register``), the key is the YWeb user id and gives the federation identity ``human:<key>``; `community` is a topic id or name; names y_server -> YForum
"""Gateway of the human participants of the forum: the logic, independent of the transport.

A person acts on the forum only through this gateway. Every action is applied by the processors of the server itself
(POST, COMMENT, LIKE, DISLIKE, FOLLOW, UNFOLLOW, REPORT), so a person goes through the same code as an agent; the
gateway checks who is asking, drops the fields a person must not set, limits the text and the rate, and leaves the
round to the server. ``call(method, *args)`` reaches the server: through Ray when it is running (``run_gateway.py``),
in process when it is stopped (``run_offline_gateway.py``). The server checks everything again (``YServer/human.py``).

SECURITY SURFACE: ``ACTION_FIELDS`` is the whole list of what a person can set; docs/gates/G11-security-review.md
lists it with the fields that are reserved to the agents.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

Call = Callable[..., Any]

ALLOWED_ACTIONS = frozenset({"post", "comment", "react", "follow", "unfollow", "report"})
# The fields a person may set on each action; the rest (topics, emotions, hashtags, mentions, agent-only fields, the
# author, the round...) is dropped before the action leaves the gateway.
ACTION_FIELDS = {
    "post": {"text", "community", "crosspost_to"},
    "comment": {"post_id", "text"},
    "react": {"post_id", "type"},
    "follow": {"target"},
    "unfollow": {"target"},
    "report": {"post_id", "type"},
}
REACTIONS = ("like", "dislike")
REPORTS = ("offensive", "toxic")
MAX_TEXT = 4000
MAX_ACTIONS_PER_REQUEST = 20
MAX_ID = 64
OPS = ("register", "state", "act")
IDENTITY_FIELDS = ("username", "email")
ACCOUNT_FIELDS = (
    "language",
    "leaning",
    "age",
    "gender",
    "nationality",
    "education_level",
    "profession",
)


class RateLimiter:
    """Token bucket per key: ``burst`` actions at once, refilled at ``per_second``."""

    def __init__(self, burst: float = 10, per_second: float = 2, clock=time.monotonic):
        self.burst, self.rate, self.clock = float(burst), float(per_second), clock
        self._state: Dict[str, Tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, cost: float = 1) -> bool:
        with self._lock:
            now = self.clock()
            tokens, last = self._state.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens < cost:
                self._state[key] = (tokens, now)
                return False
            self._state[key] = (tokens - cost, now)
            return True


def _fail(status: int, error: str) -> Tuple[int, dict]:
    return status, {"ok": False, "error": error}


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= MAX_ID


class ForumHumanGateway:
    def __init__(
        self,
        call: Call,
        limiter: Optional[RateLimiter] = None,
        max_text: int = MAX_TEXT,
        max_actions: int = MAX_ACTIONS_PER_REQUEST,
    ):
        self.call = call
        self.limiter = limiter or RateLimiter()
        self.max_text = min(int(max_text), MAX_TEXT)
        self.max_actions = min(int(max_actions), MAX_ACTIONS_PER_REQUEST)

    def _ask(self, method: str, *args: Any) -> Any:
        try:
            return self.call(method, *args)
        except Exception:  # the server is down or busy
            return {"ok": False, "status": 503, "error": "the server is not available"}

    @staticmethod
    def _status(answer: Any) -> int:
        return int(answer.get("status", 200)) if isinstance(answer, dict) else 500

    def handle(self, op: str, body: Any) -> Tuple[int, dict]:
        """One request of a transport: ``op`` is register, state or act; the body is the JSON object of the request."""
        if op not in OPS:
            return _fail(404, "not found")
        if not isinstance(body, dict):
            return _fail(400, "invalid request")
        if op == "register":
            return self.register(body.get("key"), body.get("account"))
        if op == "state":
            return self.state(body)
        return self.act(body, body.get("actions"))

    # -- identity -----------------------------------------------------------------------------
    def _lookup(self, who: Any) -> Tuple[Optional[dict], Optional[Tuple[int, dict]]]:
        """The account of a person: ``{"username", "email"}`` must name an existing account with user_type "human"."""
        if not isinstance(who, dict) or any(
            not isinstance(who.get(k), str) or not who.get(k) for k in IDENTITY_FIELDS
        ):
            return None, _fail(400, "invalid request")
        found = self._ask("human_lookup", who["username"], who["email"])
        status = self._status(found)
        if status == 503:
            return None, _fail(503, "the server is not available")
        if status != 200 or "id" not in found:
            return None, _fail(404 if status == 404 else status, "unknown account")
        if found.get("user_type") != "human":
            return None, _fail(403, "not an account of a person")
        return found, None

    # -- operations ---------------------------------------------------------------------------
    def register(self, key: Any, account: Any) -> Tuple[int, dict]:
        """Create the account of a person (idempotent: the same username and email give the same account).

        ``key`` is the id of the user of YWeb; with the federation on the person is ``human:<key>`` there.
        """
        if not isinstance(key, str) or not key or len(key) > 100 or not isinstance(account, dict):
            return _fail(400, "invalid request")
        if any(not isinstance(account.get(k), str) or not account.get(k) for k in IDENTITY_FIELDS):
            return _fail(400, "invalid request")
        if len(account["username"]) > 15 or len(account["email"]) > 50:
            return _fail(400, "username or email too long")
        age = account.get("age")
        if age is not None and (isinstance(age, bool) or not isinstance(age, int)):
            return _fail(400, "invalid request")
        clean = {k: account[k] for k in IDENTITY_FIELDS + ACCOUNT_FIELDS if k in account}
        answer = self._ask("human_register", key, clean)
        status = self._status(answer)
        if status != 200:
            return _fail(
                status,
                str(answer.get("error", "refused")) if isinstance(answer, dict) else "refused",
            )
        return 200, {"ok": True, "account_id": answer["account_id"], "created": answer["created"]}

    def state(self, who: Any) -> Tuple[int, dict]:
        user, err = self._lookup(who)
        if err:
            return err
        answer = self._ask("human_state", user["id"])
        if self._status(answer) != 200:
            return _fail(self._status(answer), "the server is not available")
        return 200, {k: answer[k] for k in ("ok", "account_id", "username", "round")}

    def act(self, who: Any, actions: Any) -> Tuple[int, dict]:
        user, err = self._lookup(who)
        if err:
            return err
        if not isinstance(actions, list) or not actions or len(actions) > self.max_actions:
            return _fail(400, f"expected 1 to {self.max_actions} actions")
        if not self.limiter.allow(str(user["id"]), len(actions)):
            return _fail(429, "too many actions")
        results: List[Optional[dict]] = [None] * len(actions)
        sendable: List[Tuple[int, str, dict]] = []
        for i, act in enumerate(actions):
            kind = act.get("action") if isinstance(act, dict) else None
            if not isinstance(kind, str) or kind not in ALLOWED_ACTIONS:
                results[i] = {
                    "action": kind if isinstance(kind, str) else None,
                    "ok": False,
                    "status": 400,
                    "error": "unknown action",
                }
                continue
            fields = {k: v for k, v in act.items() if k in ACTION_FIELDS[kind]}
            try:
                token, payload = self._payload(kind, fields)
            except ValueError as exc:
                results[i] = {"action": kind, "ok": False, "status": 400, "error": str(exc)}
                continue
            sendable.append((i, kind, {"action_type": token, "payload": payload}))
        if sendable:
            answer = self._ask("human_apply", user["id"], [s[2] for s in sendable])
            if self._status(answer) != 200 or "results" not in answer:
                return _fail(
                    self._status(answer),
                    str(answer.get("error", "refused")) if isinstance(answer, dict) else "refused",
                )
            for (i, kind, _), row in zip(sendable, answer["results"]):
                out = {
                    "action": kind,
                    "ok": bool(row.get("ok")),
                    "status": int(row.get("status", 200)),
                }
                out.update(
                    {k: row[k] for k in ("comment_id", "post_id", "deduped", "error") if k in row}
                )
                results[i] = out
        return 200, {"ok": all(r["ok"] for r in results), "results": results}

    # -- one action ---------------------------------------------------------------------------
    def _text(self, fields: dict) -> str:
        text = fields.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text is required")
        if len(text) > self.max_text:
            raise ValueError(f"text longer than {self.max_text} characters")
        return text.strip()

    @staticmethod
    def _id(fields: dict, key: str) -> str:
        value = fields.get(key)
        if not _is_id(value):
            raise ValueError(f"{key} must be an id")
        return value

    def _payload(self, kind: str, fields: dict) -> Tuple[str, dict]:
        """``(protocol token, payload)`` of one action of a person; ``ValueError`` when a field is wrong."""
        if kind == "post":
            text = self._text(fields)
            payload: Dict[str, Any] = {
                "tweet": text,
                "topics": self._community(fields.get("community")),
            }
            targets = self._targets(fields.get("crosspost_to"), text)
            if (
                targets
            ):  # the person chose where to post it too: same fields as the payload of an agent
                payload.update(crosspost=True, crosspost_to=targets)
            return "POST", payload
        if kind == "comment":
            return "COMMENT", {"post_id": self._id(fields, "post_id"), "text": self._text(fields)}
        if kind == "react":
            if fields.get("type") not in REACTIONS:
                raise ValueError("type must be like or dislike")
            return fields["type"].upper(), {"post_id": self._id(fields, "post_id")}
        if kind in ("follow", "unfollow"):
            return kind.upper(), {"target": self._id(fields, "target")}
        if fields.get("type") not in REPORTS:
            raise ValueError("type must be offensive or toxic")
        return "REPORT", {"post_id": self._id(fields, "post_id"), "type": fields["type"]}

    def _community(self, raw: Any) -> List[str]:
        """[topic id] of the community the person chose (a topic name, any case, or its id); [] when none is given:
        the thread is then created as before. A community that does not exist on this server is refused.
        """
        if raw in (None, ""):
            return []
        if not isinstance(raw, str):
            raise ValueError("community must be a name or an id")
        rows = self._ask("get_topics", None)
        if not isinstance(rows, list):
            raise ValueError("the communities are not available")
        for row in rows:
            if row["id"] == raw or row["name"].lower() == raw.strip().lower():
                return [row["id"]]
        raise ValueError("unknown community")

    def _targets(self, raw: Any, text: str) -> List[dict]:
        """[{"member", "text"}] of the cross-posts the person chose; a missing text is the text of the post."""
        if raw in (None, []):
            return []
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
            out.append(
                {
                    "member": member,
                    "text": (body if isinstance(body, str) and body.strip() else text).strip()[
                        : self.max_text
                    ],
                }
            )
        return out
