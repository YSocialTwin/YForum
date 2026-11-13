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
import subprocess
import sys
from pathlib import Path

IMPORTS = """import hashlib
import json
import logging
import math
import random
import re
import uuid
import numpy as np

from YForum import prompt_store
from YForum.YClient import content_store
from YForum.YClient.content_store import ImagePosts
from YForum.YClient.annotator import Annotator
from YForum.YClient import federation
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum import protocol_tokens
from YForum.YClient.llm.direct import AssistantAgent
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.memory_runtime import build_agent_memory_engine
from YForum.YClient.stress_reward.update_system import StressRewardSystem, deep_update
from YForum.YClient.topic_sampling import pick_topic_index
import YForum.YClient.opinion_dynamics as op_dynamics

try:  # the memory engine is a declared dependency (yclient-memory), optional at import time (F9)
    from yclient_memory.contracts import (
        BrowseMemoryRequest,
        CommentMemoryEvent,
        PostMemoryEvent,
        PostStyleRequest,
        ReplyMemoryRequest,
        VoteMemoryEvent,
    )
except ImportError:  # the reference falls back to a plain attribute holder

    class _MemoryContractFallback:
        def __init__(self, **kwargs):
            for key, value in kwargs.items():
                setattr(self, key, value)

    BrowseMemoryRequest = _MemoryContractFallback
    CommentMemoryEvent = _MemoryContractFallback
    PostMemoryEvent = _MemoryContractFallback
    PostStyleRequest = _MemoryContractFallback
    ReplyMemoryRequest = _MemoryContractFallback
    VoteMemoryEvent = _MemoryContractFallback

get = http_shim.get
post = http_shim.post

_MEMORY_RUN_ID = None
_MEMORY_RESET_DONE = False
_MEMORY_LAST_DIGEST_UPDATE_ROUND = None


def log_execution_time(func):
    return func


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


def _no_id(value):
    # "no user": None, zero or the -1 sentinel (the reference tests ``<= 0``)
    return value is None or str(value).strip() in ("", "0", "-1")
"""

METHODS = [
    # text cleaning and extraction
    "_normalize_post_text",
    "_normalize_comment_text",
    "_comment_dedupe_key",
    "_has_recent_identical_comment",
    "_record_recent_comment",
    "_sentence_count",
    "_trim_text_to_limits",
    "_is_text_over_limits",
    "_rewrite_text_to_limits",
    "_normalize_comment_for_repetition",
    "_record_generated_comment",
    "_looks_repetitive_comment",
    "_is_thread_duplicate",
    "_enforce_text_limits",
    "_parse_structured_post_text",
    "_validate_structured_post_text",
    "_validate_structured_post_text_legacy",
    "_repair_structured_post_text",
    "_build_comment_client_action_id",
    "_is_recent_duplicate",
    "_AGENT__record_post",
    "_AGENT__effify",
    "_custom_features_persona_clause",
    "_augment_roleplay_prompt_with_custom_features",
    "_handler_auto_reply_turns",
    "_extract_optional_emotion_eval",
    "_AGENT__extract_components",
    "_is_prompt_scaffold",
    "_strip_prompt_scaffold",
    "_looks_like_emotion_payload",
    "_extract_chat_messages",
    "_extract_emotion_chat_content",
    "_extract_generated_chat_content",
    "_is_generated_text_usable",
    "_AGENT__clean_emotion",
    "_AGENT__clean_text",
    "_strip_trailing_emotion_fragment",
    # forum reply quality, thread browsing
    "_forum_basic_text_quality",
    "_forum_texts_are_redundant",
    "_analyze_forum_reply_target",
    "_filter_forum_browse_candidates",
    "_build_comment_style_options",
    "_forum_forced_skip_reason",
    "_format_forum_target_quality_hint",
    "_log_comment_style_selection",
    "_thread_browse_score",
    "_format_thread_browse_line",
    "_thread_tree_dfs_order",
    "_build_thread_analysis_maps",
    "_parse_choice_number",
    "_select_comment_style",
    "_extract_report_type",
    "_decide_report_type",
    "_memory_truncate",
    "__get_fresh_llm_config",
    "_decode_json_response",
    # prompt blocks
    # opinion dynamics and stress/reward (F8): the state kept by the agent and what it asks of / writes to the server
    "_cold_start_opinion_value",
    "_ensure_opinion_map",
    "_normalize_stubborn_topics",
    "_is_stubborn_topic",
    "_post_json_api",
    "_init_stress_reward_config",
    "_stress_reward_clamp01",
    "refresh_stress_reward_state",
    "current_stress_reward_churn_probability",
    "current_stress_reward_activity_effect",
    "evaluate_stress_reward_churn",
    "_stress_reward_extract_json_obj",
    "_annotate_stress_reward_text",
    "_persist_stress_reward_variations",
    "_apply_stress_reward_reaction",
    "_apply_stress_reward_comment",
    "_apply_stress_reward_share",
    "_get_user_opinions_map",
    "_persist_user_opinions",
    "_get_post_topic_names",
    "_build_current_opinion_payload",
    "_seed_initial_opinions_if_needed",
    "new_opinions",
    "_record_self_post_opinions",
    "churn_system",
    "_stress_likert_bucket",
    "_stress_prompt_block",
    "_append_stress_level_to_prompt",
    "_append_system_messages_to_prompt",
    "_get_active_system_messages",
    # per-round writing state
    "reset_round_post_count",
    "_get_llm_config_for_write_action",
    "_record_writing_action",
    "_consume_proactive_affect_budget",
    # the call sites: they talk to the server through ``post``/``get`` (``http_shim``), which answers reads from the link
    # and turns writes into actions for the batch (the executor sends them)
    "select_action",
    "post",
    "comment",
    "reply",
    "reaction",
    "report",
    "vote",
    "follow",
    "cast",
    "_AGENT__evaluate_follow",
    "_AGENT__get_thread",
    "_AGENT__get_thread_tree",
    "_AGENT__get_post",
    "_AGENT__get_interests",
    "_AGENT__update_user_interests",
    "get_user_from_post",
    "get_username_from_post",
    "_resolve_forum_reply_target_meta",
    "_select_comment_target_via_thread_browse",
    "_extract_last_thread_message",
    "_memory_use_subtle_prompt_mode",
    "_build_effective_affect_signal",
    # topic freshness and thread roots (the legacy helpers the reference uses when no memory engine is attached)
    "_memory_get_thread_root_id",
    "_memory_get_author_id_and_username",
    "_memory_get_recent_root_posts",
    "_memory_parse_root_post_text",
    "_post_root_origin_kind",
    "_post_topic_fingerprint",
    "_post_topic_overlap_score",
    "_post_find_recent_topic_matches",
    "_post_find_recent_topic_matches_legacy",
    "_decision_compact_text",
    "_memory_normalize_toxicity_label",
    "_memory_is_low_toxicity_profile",
    "_memory_reply_references_recalled_item",
    "_memory_reply_references_recalled_item_legacy",
    "_summarize_agent_for_follow_back",
    "_should_reciprocate_follow_event",
    # news, images and shared posts (F10): the content store and the feeds are the client's (news_feeds), the writes go
    # through the shim (``/news``, ``/image_post``, ``/comment_image`` and ``/share`` are actions of the batch)
    "select_news",
    "select_link",
    "select_standalone_image",
    "select_image",
    "_annotate_image_if_needed",
    "_caption_leaks_description",
    "_strip_reproduced_article_content",
    "_AGENT__get_article",
    "_select_share_style",
    "share_link",
    "share_image",
    "comment_image",
    "share",
    # cross-post as an agent action (F11): the agent's own version of its post for another platform and its decision to
    # cross-post; the federation module is the client's (``YForum.YClient.federation``)
    "_crosspost_adapt",
    "_crosspost_decider",
    "_crosspost_decide",
    "_crosspost_has_model",
]

# module-level constants of the reference that the copied methods use
CONSTANTS = ["_MEMORY_CALLBACK_STOPWORDS", "_HIGH_AFFECT_CALLBACK_MARKERS"]
# plain integer constants of the reference (limits of the prompt budgets), copied by name
INT_CONSTANTS = r"^(DEFAULT|MAX)_(MEMORY|OLLAMA)_[A-Z_]+$|^MAX_MAX_THREAD_CONTEXT_CHARS$"
# every method of the reference Agent whose name has one of these words is copied (the memory, the affect signals and
# the decision log of F9), besides the explicit list above
AUTO_WORDS = ("memory", "affect", "decision")
# module-level functions of the reference that the copied methods use
FUNCTIONS = ["_stress_reward_settings_from_config"]


# methods of the reference that stay out although their name matches (none yet)
AUTO_SKIP = set()

ID_PATTERNS = [
    r'node\.get\("post_id"\)',
    r'candidate\.get\("post_id"\)',
    r'near_node\.get\("post_id"\)',
    r'\(p or \{\}\)\.get\("post_id"\)',
    r'\(node or \{\}\)\.get\("post_id"\)',
    r'p\.get\("post_id"\)',
    r"thread_root_id",
    r"parent_post_id",
    r"post_id",
    r"tid",
    r"self\.user_id",
    r"parent",
    r"target",
    r"seed_post_id",
    r"target_post_id",
    r"selected_post_id",
    r"mention_user_id",
    r"c",
    r"selected_post\[0\]",
    r"selected",
    r"uid",
    r"root_id",
    r"current",
    r"seed_id",
    r"candidate_id",
    r"other_user_id",
    r"[a-z_]*(?:user_id|post_id|root_id|_uid)",
    r"self\.agent\.user_id",
    r"item_id",
    r"sid",
    r"pid",
    r'getattr\(self, "user_id", -1\) or -1',
    r"ct",
    r'[a-z_]+\.get\("(?:post_id|user_id)"\)',
    r'target\.get\("post_id", seed_post_id\)',
    r"random\.sample\(candidates, min\(1, len\(candidates\)\)\)\[0\]",
]

# a comparison that only makes sense for integer ids: "a real parent" is anything but the root sentinels
LITERAL_PATCHES = [
    # F10: ``select_link`` imports ``logging`` inside two ``except`` blocks, which makes the name local to the whole method:
    # its first use (the missing content store) raises UnboundLocalError in the reference. The module imports logging.
    (
        "                # Handle schema mismatch - Y_Web database doesn't have remote_article_id column\n                import logging\n",
        "                # Handle schema mismatch - Y_Web database doesn't have remote_article_id column\n",
    ),
    (
        "            # Handle schema mismatch - Y_Web database doesn't have remote_article_id column\n            import logging\n",
        "            # Handle schema mismatch - Y_Web database doesn't have remote_article_id column\n",
    ),
    # F10: the feed reader is the client's (YForum.YClient.news_feeds)
    (
        "from y_client.news_feeds.feed_reader import News",
        "from YForum.YClient.news_feeds.feed_reader import News",
    ),
    (
        "int(ct) if ct is not None and int(ct) > 0 else None",
        'ct if ct is not None and ct not in ("-1", -1, 0, "0", "") else None',
    ),
    # ids are UUIDs: there is no numeric order to break a tie by, the order of the rows stands
    ('-int(row.get("id") or 0),', "0,"),
    # F8: user ids of the stress/reward and opinion code are UUID strings; "no user" is None, 0 or the -1 sentinel
    (
        'int(user_id if user_id is not None else getattr(self, "user_id", 0) or 0)',
        '_pid(user_id if user_id is not None else getattr(self, "user_id", 0) or 0)',
    ),
    ("if target_user_id <= 0:", "if _no_id(target_user_id):"),
    ("target_user_id = int(target_user_id)", "target_user_id = _pid(target_user_id)"),
    (
        'if target_user_id <= 0 or target_user_id == getattr(self, "user_id", None):',
        'if _no_id(target_user_id) or target_user_id == getattr(self, "user_id", None):',
    ),
    ('"user_id": int(target_user_id),', '"user_id": _pid(target_user_id),'),
    ('{"user_id": int(user_id)}', '{"user_id": _pid(user_id)}'),
    (
        "int(id_interacted_with if id_interacted_with is not None else -1)",
        "_pid(id_interacted_with if id_interacted_with is not None else -1)",
    ),
    ("int(id_post if id_post is not None else -1)", "_pid(id_post if id_post is not None else -1)"),
    ("author_id = int(legacy_author)", "author_id = _pid(legacy_author)"),
]


# the id of an article that the server answers (a UUID string in YForum, D-1), read as an integer by the reference
ARTICLE_ID_ANSWER = re.compile(
    r'\bint\(\s*(json\.loads\(res\.__dict__\["_content"\]\.decode\("utf-8"\)\)\s*\[\s*"article_id"\s*\])\s*\)'
)


def use_ids(source: str) -> str:
    """``int(<an id>)`` becomes ``_pid(<an id>)``: ids are UUID strings in YForum (D-1)."""
    for old, new in LITERAL_PATCHES:
        source = source.replace(old, new)
    source = ARTICLE_ID_ANSWER.sub(r"_pid(\1)", source)
    for pattern in ID_PATTERNS:
        source = re.sub(r"\bint\((" + pattern + r")\)", r"_pid(\1)", source)
    return source


PAGE_IMPORTS = """import copy
import json
import re

import numpy as np

from YForum import prompt_store
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum.YClient import content_store
from YForum.YClient.llm.direct import AssistantAgent
from YForum.YClient.llm_agent.http_shim import post
from YForum.YClient.news_feeds.feed_reader import NewsFeed


def log_execution_time(func):
    return func
"""

# the methods of the news page of the reference (``PageAgent``): a page only posts news, it neither comments nor replies
PAGE_METHODS = [
    "__get_fresh_llm_config",
    "select_action",
    "select_news",
    "comment",
    "reply",
    "news",
    "__effify",
    "__extract_components",
    "__strip_reproduced_content",
]


def write_page_methods(reference_client: Path, out: Path) -> None:
    """Writes ``page_methods.py``: the methods of ``PageAgent`` copied verbatim (F10)."""
    source_path = reference_client / "y_client" / "classes" / "page_agent.py"
    text = source_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    tree = ast.parse(text)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageAgent")
    found = {}
    for node in cls.body:
        if isinstance(node, ast.FunctionDef):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
            found[node.name] = "\n".join(lines[start : node.end_lineno])
    missing = [m for m in PAGE_METHODS if m not in found]
    if missing:
        raise SystemExit(f"not found in the reference page agent: {missing}")
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    header = (
        "# Provenance: copied from YClientReddit y_client/classes/page_agent.py (commit 7339e56).\n"
        "# Changes: only the methods listed in tools/extract_llm_agent.py (PAGE_METHODS), verbatim, inside a mixin named PageAgent so that private names mangle as in the reference; the imports are YForum's (the model classes are the direct ones, F6; the server calls go through the shim); formatted with isort and black;\n"
        "# written by tools/extract_llm_agent.py, do not edit by hand.\n"
        f'"""News page methods of the reference (source sha256 {digest}). See tools/extract_llm_agent.py."""\n\n'
    )
    body = "\n\n".join(found[m] for m in PAGE_METHODS)
    cls_head = (
        "class PageAgent:\n"
        '    """Name kept so that private names (``__effify``) mangle as in the reference (``_PageAgent__effify``)."""\n\n'
    )
    out.write_text(
        header + PAGE_IMPORTS + "\n\n" + cls_head + body + "\n", encoding="utf-8"
    )
    subprocess.run([sys.executable, "-m", "isort", "-q", str(out)], check=True)
    subprocess.run([sys.executable, "-m", "black", "-q", "-l", "100", str(out)], check=True)
    print(f"{len(PAGE_METHODS)} page methods written to {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-client", required=True)
    ap.add_argument(
        "--out",
        default=str(
            Path(__file__).resolve().parent.parent
            / "YForum"
            / "YClient"
            / "llm_agent"
            / "reference_methods.py"
        ),
    )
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
    listed = {m.replace("_AGENT__", "__") for m in METHODS}
    auto = [
        n
        for n in found
        if n not in listed and any(w in n for w in AUTO_WORDS) and n not in AUTO_SKIP
    ]
    for m in list(METHODS) + auto:
        name = m.replace("_AGENT__", "__")
        if name not in found:
            missing.append(name)
            continue
        sources.append(found[name])
    if missing:
        raise SystemExit(f"not found in the reference: {sorted(set(missing))}")
    functions = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS:
            functions.append(ast.get_source_segment(text, node))
    constants = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in CONSTANTS for t in node.targets
        ):
            constants.append(ast.get_source_segment(text, node))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and re.match(INT_CONSTANTS, t.id) for t in node.targets
        ):
            constants.append(ast.get_source_segment(text, node))
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    header = (
        "# Provenance: copied from YClientReddit y_client/classes/base_agent.py (commit 7339e56).\n"
        "# Changes: only the methods listed in tools/extract_llm_agent.py, verbatim, inside a mixin, except int(<id>) -> _pid(<id>) (ids are strings, D-1), the parent test of a post (root sentinels), one id tie-break; formatted with isort and black;\n"
        "# module-level names they use are defined at the top; written by tools/extract_llm_agent.py, do not edit by hand.\n"
        f'"""Reference methods of the LLM agent (source sha256 {digest}). See tools/extract_llm_agent.py."""\n\n'
    )
    body = use_ids("\n\n".join(sources))
    cls_head = (
        "class Agent:\n"
        '    """Name kept so that private names (``__clean_text``) mangle as in the reference (``_Agent__clean_text``)."""\n\n'
    )
    Path(args.out).write_text(
        header
        + IMPORTS
        + "\n\n"
        + "\n\n".join(constants)
        + "\n\n\n"
        + "\n\n\n".join(functions)
        + "\n\n\n"
        + cls_head
        + body
        + "\n",
        encoding="utf-8",
    )
    # the repository is black-formatted (CI): the copy differs from the reference in white space only
    subprocess.run([sys.executable, "-m", "isort", "-q", args.out], check=True)
    subprocess.run([sys.executable, "-m", "black", "-q", "-l", "100", args.out], check=True)
    print(f"{len(sources)} methods written to {args.out}")
    write_page_methods(Path(args.reference_client), Path(args.out).parent / "page_methods.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
