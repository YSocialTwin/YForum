#!/usr/bin/env python3
"""Writes YForum/YClient/llm_agent/reference_methods.py: methods of the reference agent copied verbatim.

    python tools/extract_llm_agent.py --reference-client ../YClientReddit

The pure parts of ``y_client/classes/base_agent.py`` (text cleaning, length limits, anti-repetition, structured posts,
forum reply-quality filters, comment styles, prompt blocks) are copied method by method with ``ast`` so that the YForum
LLM agent behaves like the reference line for line; what the methods need from the agent (``self.prompts``,
``self.llm_config``, ...) is supplied by ``LLMAgent`` (``agent.py``). Methods that talk to the server are not copied:
they are rewritten against the server link.
"""

import argparse
import ast
import hashlib
import re
from pathlib import Path

IMPORTS = """import hashlib
import json
import random
import re

import numpy as np

from YForum import prompt_store
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum.YClient.llm.direct import AssistantAgent

DEFAULT_MAX_THREAD_CONTEXT_CHARS = 3200
_PROMPT_SCAFFOLD_PATTERNS = [
    re.compile(r"\\bmemory tier [abc]\\b", re.IGNORECASE),
    re.compile(r"\\bmemory context\\b", re.IGNORECASE),
    re.compile(r"\\bmemory search brief\\b", re.IGNORECASE),
    re.compile(r"\\bmemory pack\\b", re.IGNORECASE),
    re.compile(r"\\bfacts pack\\b", re.IGNORECASE),
    re.compile(r"\\bi am the handler\\b", re.IGNORECASE),
    re.compile(r"\\bwrite a new caption\\b", re.IGNORECASE),
    re.compile(r"\\byour interests\\s*\\(pick one\\)\\b", re.IGNORECASE),
]
NO_EM_EN_DASH_PROMPT_RULE = prompt_store.get("base_agent__module__1")


def _pid(value):
    # an id as the reference uses it (an int) or as YForum has it (a UUID string; -1 is the root sentinel)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if re.fullmatch(r"-?\\d+", text):
        return int(text)
    return text
"""

METHODS = [
    # text cleaning and extraction
    "_normalize_post_text", "_normalize_comment_text", "_comment_dedupe_key", "_has_recent_identical_comment",
    "_record_recent_comment", "_sentence_count", "_trim_text_to_limits", "_is_text_over_limits",
    "_rewrite_text_to_limits", "_normalize_comment_for_repetition", "_record_generated_comment",
    "_looks_repetitive_comment", "_is_thread_duplicate", "_enforce_text_limits", "_parse_structured_post_text",
    "_validate_structured_post_text", "_validate_structured_post_text_legacy", "_repair_structured_post_text",
    "_build_comment_client_action_id", "_is_recent_duplicate", "_AGENT__record_post", "_AGENT__effify",
    "_custom_features_persona_clause", "_augment_roleplay_prompt_with_custom_features", "_handler_auto_reply_turns",
    "_extract_optional_emotion_eval", "_AGENT__extract_components", "_is_prompt_scaffold", "_strip_prompt_scaffold",
    "_looks_like_emotion_payload", "_extract_chat_messages", "_extract_emotion_chat_content",
    "_extract_generated_chat_content", "_is_generated_text_usable", "_AGENT__clean_emotion", "_AGENT__clean_text",
    "_strip_trailing_emotion_fragment",
    # forum reply quality, thread browsing
    "_forum_basic_text_quality", "_forum_texts_are_redundant", "_analyze_forum_reply_target",
    "_filter_forum_browse_candidates", "_build_comment_style_options", "_forum_forced_skip_reason",
    "_format_forum_target_quality_hint", "_log_comment_style_selection", "_thread_browse_score",
    "_format_thread_browse_line", "_thread_tree_dfs_order", "_build_thread_analysis_maps", "_parse_choice_number",
    "_select_comment_style", "_extract_report_type", "_decide_report_type", "_memory_truncate", "__get_fresh_llm_config", "_decode_json_response",
    # prompt blocks
    "_stress_likert_bucket", "_stress_prompt_block", "_append_stress_level_to_prompt",
    "_append_system_messages_to_prompt", "_get_active_system_messages",
    # per-round writing state
    "reset_round_post_count", "_get_llm_config_for_write_action", "_record_writing_action",
    "_consume_proactive_affect_budget",
]


ID_PATTERNS = [
    r'node\.get\("post_id"\)', r'candidate\.get\("post_id"\)', r'near_node\.get\("post_id"\)',
    r'\(p or \{\}\)\.get\("post_id"\)', r'\(node or \{\}\)\.get\("post_id"\)', r'p\.get\("post_id"\)',
    r"thread_root_id", r"parent_post_id", r"post_id", r"tid", r"self\.user_id", r"parent",
]


def use_ids(source: str) -> str:
    """``int(<an id>)`` becomes ``_pid(<an id>)``: ids are UUID strings in YForum (D-1)."""
    for pattern in ID_PATTERNS:
        source = re.sub(r"\bint\((" + pattern + r")\)", r"_pid(\1)", source)
    return source


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-client", required=True)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "YForum" / "YClient" / "llm_agent" / "reference_methods.py"))
    args = ap.parse_args(argv)
    source_path = Path(args.reference_client) / "y_client" / "classes" / "base_agent.py"
    text = source_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    tree = ast.parse(text)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Agent")
    found = {}
    for node in cls.body:
        if isinstance(node, ast.FunctionDef):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
            found[node.name] = "\n".join(lines[start : node.end_lineno])
    missing = []
    sources = []
    for m in METHODS:
        name = m.replace("_AGENT__", "__")
        if name not in found:
            missing.append(name)
            continue
        sources.append(found[name])
    if missing:
        raise SystemExit(f"not found in the reference: {sorted(set(missing))}")
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    header = (
        "# Provenance: copied from YClientReddit y_client/classes/base_agent.py (commit 7339e56).\n"
        "# Changes: only the methods listed in tools/extract_llm_agent.py, verbatim, inside a mixin, except int(<id>) -> _pid(<id>) (ids are strings, D-1); module-level names they use\n"
        "# are defined at the top; written by tools/extract_llm_agent.py, do not edit by hand.\n"
        f'"""Reference methods of the LLM agent (source sha256 {digest}). See tools/extract_llm_agent.py."""\n\n'
    )
    body = use_ids("\n\n".join(sources))
    cls_head = (
        "class Agent:\n"
        '    """Name kept so that private names (``__clean_text``) mangle as in the reference (``_Agent__clean_text``)."""\n\n'
    )
    Path(args.out).write_text(header + IMPORTS + "\n\n" + cls_head + body + "\n", encoding="utf-8")
    print(f"{len(sources)} methods written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
