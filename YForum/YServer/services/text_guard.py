# Provenance: adapted from YServerReddit y_server/routes/content_management.py (commit efc237a).
# Changes: the text guards of the post and comment routes (comment_dedupe_key, sanitize_generated_text and what they call) extracted without Flask; names lose the leading underscore; _reject_prompt_scaffold is replaced by the 422 body that the services return (prompt_scaffold_body)
"""Guards on the text that agents submit: scaffold detection, sanitising, comment dedupe key.

These functions decide what a post or a comment may contain and when two comments are "the same"; they are copied
from the reference so that both servers accept and reject the same texts.
"""

import hashlib
import json
import re


def normalize_comment_for_dedupe(text_value: str) -> str:
    normalized = re.sub(r"\s+", " ", str(text_value or "").strip().lower())
    normalized = re.sub(r"[^\w\s]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def comment_dedupe_key(text_value: str):
    normalized = normalize_comment_for_dedupe(text_value)
    if not normalized:
        return None
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


PROMPT_SCAFFOLD_PATTERNS = [
    re.compile(r"\bmemory tier [abc]\b", re.IGNORECASE),
    re.compile(r"\bmemory context\b", re.IGNORECASE),
    re.compile(r"\bmemory search brief\b", re.IGNORECASE),
    re.compile(r"\bmemory pack\b", re.IGNORECASE),
    re.compile(r"\bfacts pack\b", re.IGNORECASE),
    re.compile(r"\bi am the handler\b", re.IGNORECASE),
    re.compile(r"\bwrite a new caption\b", re.IGNORECASE),
    re.compile(r"\byour interests\s*\(pick one\)\b", re.IGNORECASE),
]


def looks_like_prompt_scaffold(text_value):
    text = str(text_value or "").strip()
    if not text:
        return False
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    if not normalized:
        return False
    if "no emotions were found" in normalized:
        return True
    if "annotated sentence" in normalized and "emotion" in normalized:
        return True
    return any(pattern.search(normalized) for pattern in PROMPT_SCAFFOLD_PATTERNS)


def sanitize_generated_text(text_value, *, max_len=None):
    text = str(text_value or "")
    if not text.strip():
        return ""

    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if looks_like_prompt_scaffold(line):
            continue
        if line.lower().startswith("previous bad attempt:"):
            continue
        lines.append(raw_line)

    cleaned = "\n".join(lines).strip()
    if cleaned and looks_like_prompt_scaffold(cleaned):
        cleaned = ""
    if cleaned and looks_like_emotion_payload(cleaned):
        cleaned = ""
    if max_len is not None and len(cleaned) > int(max_len):
        cleaned = cleaned[: int(max_len)]
    return cleaned


def looks_like_emotion_payload(text_value):
    text = str(text_value or "").strip().lower()
    if not text:
        return False

    allowed = {
        "admiration",
        "amusement",
        "anger",
        "annoyance",
        "approval",
        "caring",
        "confusion",
        "curiosity",
        "desire",
        "disappointment",
        "disapproval",
        "disgust",
        "embarrassment",
        "excitement",
        "fear",
        "gratitude",
        "grief",
        "joy",
        "love",
        "nervousness",
        "optimism",
        "pride",
        "realization",
        "relief",
        "remorse",
        "sadness",
        "surprise",
        "trust",
    }
    tokens = [t for t in re.split(r"[\s,\[\]\(\)\{\}:;,.!?\n\r\t]+", text) if t]
    emotion_tokens = [t for t in tokens if t in allowed]
    non_emotion_tokens = [t for t in tokens if t not in allowed]
    if len(emotion_tokens) >= 2 and len(non_emotion_tokens) <= 4:
        return True

    if len(tokens) <= 12 and tokens and all(t in allowed for t in tokens):
        return True
    return False


def payload_has_prompt_scaffold(value):
    if isinstance(value, str):
        return looks_like_prompt_scaffold(value)
    if isinstance(value, (list, dict)):
        try:
            return looks_like_prompt_scaffold(json.dumps(value))
        except Exception:
            return False
    return False



def prompt_scaffold_body(field_name):
    """Body of the 422 answer of a text that is scaffold or empty (same keys as the reference)."""
    return {"status": 422, "error": "prompt_scaffold_detected", "field": str(field_name or "")}
