"""The forum composer's side of the human gateway, for the HPC runtime (the gateway itself is YServerReddit's)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional

import requests


def post(text: str, targets: list, community: Optional[str] = None) -> dict:
    action = {"action": "post", "text": text, "crosspost_to": targets}
    if community:
        action["community"] = (
            community  # a topic name as the forum server lists it (GET /get_topics)
        )
    return action


def build_action(text, targets, post_id=None, community=None):
    return post(text, targets, community)


def community_slug(value) -> str:
    """The slug the forum composer uses for a community (same rule as the forum pages)."""
    raw = str(value or "").strip().lower().replace("\\", "/")
    if not raw:
        return ""
    match = re.search(r"(?:^|/)r/([a-z0-9_]+)", raw)
    if match:
        return match.group(1)
    raw = re.sub(r"[^a-z0-9_/-]+", "-", raw.removeprefix("r/").strip("/")).strip("-_/")
    return raw.split("/")[0] if raw else ""


def topics(exp, session=None, server_config=None) -> List[dict]:
    """``[{id, name}]`` the forum server lists at ``GET /get_topics`` (read-only, no token); ``[]`` when it cannot be reached
    (a stopped server: the thread then goes to the default board)."""
    try:
        from y_web.sdk.federation import human_outbox as _ho

        cfg = json.loads(
            Path(server_config or _ho.service.server_config_path(exp)).read_text(
                encoding="utf-8"
            )
        )
        host, port = cfg.get("host") or "127.0.0.1", int(cfg["port"])
        resp = (session or requests).get(f"http://{host}:{port}/get_topics", timeout=5)
        data = resp.json()
        return (
            [t for t in data if isinstance(t, dict) and t.get("name")]
            if resp.status_code == 200 and isinstance(data, list)
            else []
        )
    except Exception:  # noqa: BLE001 - no community known: the default one
        return []


def community_of(exp, slug, session=None) -> Optional[str]:
    """The forum topic name behind the community the person chose in the composer (its slug), or ``None`` (default board:
    a community that is not a topic, an empty choice, or a server that cannot be reached).
    """
    wanted = community_slug(slug)
    if not wanted:
        return None
    for topic in topics(exp, session):
        if community_slug(topic["name"]) == wanted:
            return str(topic["name"])
    return None
