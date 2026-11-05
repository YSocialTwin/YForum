# Provenance: adapted from YServerReddit y_server/routes/content_management.py (commit efc237a).
# Changes: the memory helpers of the routes (json_loads_maybe, normalize_memory_query_text, build_memory_query_variants, lexical_match_details, humanize_memory_text, normalize_event_text, estimate_importance) extracted without Flask or the database; the names lose the leading underscore; identifiers are UUID strings (D-1) instead of integers (the regular expressions of humanize_memory_text accept both); estimate_importance takes the polarizing issues of the digest instead of querying for them
"""Pure policies of the agent memory: what is kept, how it is scored, how it is written for a prompt."""

import json
import math
import re
from typing import Any, Dict, Iterable, List, Optional

from YForum.YServer.memory_embedding import collapse_uuids, lexical_tokens

MEMORY_QUERY_ALIAS_MAP = {
    "dnd": ["d and d", "d&d", "dungeons and dragons"],
    "d&d": ["dnd", "d and d", "dungeons and dragons"],
    "d and d": ["dnd", "d&d", "dungeons and dragons"],
    "dungeons and dragons": ["dnd", "d&d", "d and d"],
}

EVENT_TYPES = ("comment", "post", "upvote", "downvote")
ITEM_TYPES = ("event", "reflection", "summary")

_ID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|\d+"


def json_loads_maybe(value):
    if value is None:
        return None
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            return json.loads(s)
        except Exception:
            return None
    return None


def normalize_username(value):
    if value is None:
        return None
    try:
        uname = str(value).strip().lstrip("@")
    except Exception:
        return None
    return uname or None


def normalize_memory_query_text(value):
    try:
        s = str(value or "").strip().lower()
    except Exception:
        return ""
    if not s:
        return ""
    s = collapse_uuids(s).replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_memory_query_variants(query_text) -> List[str]:
    base = str(query_text or "").strip()
    normalized = normalize_memory_query_text(base)
    out: List[str] = []
    seen = set()

    def _add(v):
        sv = str(v or "").strip()
        key = sv.lower()
        if not sv or key in seen:
            return
        seen.add(key)
        out.append(sv)

    _add(base)
    _add(normalized)
    for k, aliases in MEMORY_QUERY_ALIAS_MAP.items():
        if not normalized:
            continue
        if re.search(rf"\b{re.escape(k)}\b", normalized):
            for a in aliases:
                _add(a)
                _add(re.sub(rf"\b{re.escape(k)}\b", a, normalized))
    return out[:12]


def lexical_match_details(query_text, memory_text) -> Dict[str, Any]:
    q_tokens = lexical_tokens(query_text)
    m_tokens = lexical_tokens(memory_text)
    if not q_tokens or not m_tokens:
        return {"score": 0.0, "matched_terms": []}
    inter = sorted(q_tokens & m_tokens)
    if not inter:
        return {"score": 0.0, "matched_terms": []}
    score = float(len(inter) / math.sqrt(len(q_tokens) * len(m_tokens)))
    return {"score": score, "matched_terms": inter[:10]}


def humanize_memory_text(text_value, user_map) -> str:
    txt = str(text_value or "").strip()
    if not txt:
        return txt
    if not isinstance(user_map, dict) or not user_map:
        return txt

    def _uname(uid):
        return normalize_username(user_map.get(str(uid)))

    def _replace(prefix):
        def inner(match):
            uname = _uname(match.group(1))
            return match.group(0) if not uname else prefix.format(uname)

        return inner

    txt = re.sub(rf"\btarget_user_id\s*[:=]\s*({_ID})\b", _replace("target=@{}"), txt)
    txt = re.sub(rf"\bactor\s*:\s*({_ID})\b", _replace("actor:@{}"), txt)
    txt = re.sub(rf"\buser_id\s*[:=]\s*({_ID})\b", _replace("@{}"), txt)
    txt = re.sub(rf"\buser_id\s+({_ID})\b", _replace("@{}"), txt)
    return txt


def normalize_event_text(
    *,
    event_type,
    actor_user_id,
    target_user_id=None,
    thread_root_id=None,
    target_post_id=None,
    actor_post_id=None,
    relation_label=None,
    tone_label=None,
    salient_claim=None,
    topics=None,
) -> str:
    pieces = [f"{str(event_type or '').strip().lower()} event"]
    if actor_user_id is not None:
        pieces.append(f"actor:{actor_user_id}")
    for name, value in (
        ("target_user_id", target_user_id),
        ("thread_root_id", thread_root_id),
        ("target_post_id", target_post_id),
        ("actor_post_id", actor_post_id),
    ):
        if value is not None:
            pieces.append(f"{name}:{value}")
    if isinstance(relation_label, str) and relation_label.strip():
        pieces.append(f"relation:{relation_label.strip().lower()}")
    if isinstance(tone_label, str) and tone_label.strip():
        pieces.append(f"tone:{tone_label.strip().lower()}")
    if isinstance(salient_claim, str) and salient_claim.strip():
        pieces.append("claim:" + salient_claim.strip()[:200])

    topic_list: List[str] = []
    if isinstance(topics, list):
        topic_list = [str(x).strip() for x in topics if str(x).strip()]
    elif isinstance(topics, str):
        parsed = json_loads_maybe(topics)
        if isinstance(parsed, list):
            topic_list = [str(x).strip() for x in parsed if str(x).strip()]
        elif topics.strip():
            topic_list = [topics.strip()]
    if topic_list:
        pieces.append("topics:" + ", ".join(topic_list[:8]))
    return " | ".join([p for p in pieces if p])


def estimate_importance(
    *,
    event_type,
    relation_label=None,
    tone_label=None,
    topics=None,
    salient_claim=None,
    polarizing_issues: Optional[Iterable[str]] = None,
) -> float:
    base = {"comment": 0.45, "post": 0.35, "upvote": 0.20, "downvote": 0.35}.get(
        str(event_type or "").strip().lower(), 0.30
    )
    relation = str(relation_label or "").strip().lower()
    tone = str(tone_label or "").strip().lower()
    if relation in {"hostile", "disagree"} or tone in {"angry", "snarky"}:
        base += 0.20
    if relation in {"helpful", "funny"}:
        base += 0.15
    if isinstance(salient_claim, str) and salient_claim.strip():
        base += 0.05

    topic_list: List[str] = []
    parsed_topics = json_loads_maybe(topics)
    if isinstance(parsed_topics, list):
        topic_list = [str(x).strip().lower() for x in parsed_topics if str(x).strip()]
    elif isinstance(topics, str) and topics.strip():
        topic_list = [topics.strip().lower()]
    if topic_list and polarizing_issues is not None:
        pset = {str(x).strip().lower() for x in polarizing_issues if str(x).strip()}
        if any(t in pset for t in topic_list):
            base += 0.10
    return max(0.0, min(1.0, float(base)))
