"""``/get_stress_reward`` and ``/set_stress_reward_variations`` of YServerReddit (F8), with the identifiers of D-1.

The current value of stress (or reward) of an agent is rebuilt from the nearest aggregate before the round plus the
variations written since (clamped to [0, 1]); the result is stored as the aggregate of the round. The window is measured
in round numbers (``rounds.seq``, Q-20). Both routes answer the neutral payload (``0.0``, ``written: 0``) when the module
is off: ``stress_reward.enabled`` of the server configuration, or ``stress_reward_enabled``/``stress_reward_annotation``
(off by default, as in the reference).
"""

from typing import Any, Dict

from YForum.YServer.services.common import require_id, require_key
from YForum.YServer.services.errors import InvalidRequest


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


class StressRewardService:
    def __init__(self, services):
        self.repo = services.stress_repo
        self.config = services.config
        self.users = services.opinion_repo

    def enabled(self) -> bool:
        return bool(self.config.stress_reward_enabled)

    def _user(self, data: Dict[str, Any], key: str) -> str:
        user_id = require_id(require_key(data, key), key)
        if not self.users.user_exists(user_id):
            # the reference writes the row of a user that does not exist (SQLite does not enforce the key): DV-10
            raise InvalidRequest("user not found", 500)
        return user_id

    def get_stress_reward(self, data: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(data, dict):
            raise InvalidRequest("the body must be an object", 500)
        key = "user_id" if "user_id" in data else "agent_id"
        raw_user = require_key(data, key)
        round_id = require_id(require_key(data, "tid"), "tid")
        backward = int(data.get("backward_rounds", 24))
        payload = {"stress": 0.0, "reward": 0.0, "status": 200}
        if not self.enabled():
            return payload
        user_id = require_id(raw_user, key)
        end = self.repo.round_number(round_id)
        if end is None:
            raise InvalidRequest("unknown round", 500)
        start = end if backward <= 0 else max(0, end - backward)
        for variable in ("stress", "reward"):
            latest = self.repo.aggregate_before(user_id, variable, end)
            anchor_value, anchor_tid = (
                (latest["value"], latest["seq"]) if latest is not None else (0.0, start - 1)
            )
            total = self.repo.variation_sum(user_id, variable, anchor_tid, end)
            payload[variable] = clamp(anchor_value + total)
        self.repo.store_aggregates(user_id, round_id, {v: payload[v] for v in ("stress", "reward")})
        return payload

    def set_stress_reward_variations(self, data: Dict[str, Any]) -> Dict[str, Any]:
        if not self.enabled():
            return {"status": 200, "written": 0}
        user_id = self._user(data, "user_id")
        round_id = require_id(require_key(data, "tid"), "tid")
        action = str(data.get("action") or "").strip() or None
        variations = data.get("variations")
        if not isinstance(variations, list):
            variations = [{"variable": data.get("variable"), "value": data.get("value")}]
        rows = []
        for variation in variations:
            variable = str(variation.get("variable") or "").strip().lower()
            if variable not in {"stress", "reward"}:
                continue
            try:
                value = float(variation.get("value"))
            except (TypeError, ValueError):
                continue
            if value < -1.0 or value > 1.0:
                continue
            rows.append({"variable": variable, "value": value})
        written = self.repo.add_variations(user_id, round_id, action, rows)
        return {"status": 200, "written": written}
