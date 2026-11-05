# Provenance: copied from YClientReddit y_client/classes/base_agent.py (commit 7339e56).
# Changes: only the methods listed in tools/extract_llm_agent.py, verbatim, inside a mixin, except int(<id>) -> _pid(<id>) (ids are strings, D-1), the parent test of a post (root sentinels), one id tie-break; formatted with isort and black;
# module-level names they use are defined at the top; written by tools/extract_llm_agent.py, do not edit by hand.
"""Reference methods of the LLM agent (source sha256 72c434c50f2bdc921afe1392dd6a59a9dfe8fcba276cb6462c4e0fb1c826c84f). See tools/extract_llm_agent.py."""

import hashlib
import json
import logging
import random
import re

import numpy as np

import YForum.YClient.opinion_dynamics as op_dynamics
from YForum import prompt_store, protocol_tokens
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum.YClient.llm.direct import AssistantAgent
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.stress_reward.update_system import StressRewardSystem, deep_update
from YForum.YClient.topic_sampling import pick_topic_index

get = http_shim.get
post = http_shim.post


def log_execution_time(func):
    return func


class federation:
    # the forum does not allow reposts and has no federation in F6 (the reference's module answers the same)
    @staticmethod
    def share_allowed():
        return False

    @staticmethod
    def post_fields(*args, **kwargs):
        return {}


DEFAULT_MAX_THREAD_CONTEXT_CHARS = 3200
_PROMPT_SCAFFOLD_PATTERNS = [
    re.compile(r"\bmemory tier [abc]\b", re.IGNORECASE),
    re.compile(r"\bmemory context\b", re.IGNORECASE),
    re.compile(r"\bmemory search brief\b", re.IGNORECASE),
    re.compile(r"\bmemory pack\b", re.IGNORECASE),
    re.compile(r"\bfacts pack\b", re.IGNORECASE),
    re.compile(r"\bi am the handler\b", re.IGNORECASE),
    re.compile(r"\bwrite a new caption\b", re.IGNORECASE),
    re.compile(r"\byour interests\s*\(pick one\)\b", re.IGNORECASE),
]
NO_EM_EN_DASH_PROMPT_RULE = prompt_store.get("base_agent__module__1")


def _pid(value):
    # an id as the reference uses it (an int) or as YForum has it (a UUID string; -1 is the root sentinel)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _no_id(value):
    # "no user": None, zero or the -1 sentinel (the reference tests ``<= 0``)
    return value is None or str(value).strip() in ("", "0", "-1")


_HIGH_AFFECT_CALLBACK_MARKERS = [
    "i remember",
    "you said",
    "last time",
    "this reminds me",
    "same thing happened",
    "again with",
    "like before",
    "as before",
]

_MEMORY_CALLBACK_STOPWORDS = {
    "about",
    "after",
    "again",
    "against",
    "because",
    "before",
    "being",
    "between",
    "could",
    "every",
    "first",
    "from",
    "have",
    "just",
    "last",
    "make",
    "many",
    "much",
    "only",
    "other",
    "really",
    "same",
    "some",
    "that",
    "their",
    "there",
    "these",
    "they",
    "this",
    "those",
    "very",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
}


def _stress_reward_settings_from_config(config):
    settings = {
        "enabled": False,
        "backward_rounds": 24,
        "system": {},
    }
    if not isinstance(config, dict):
        return settings

    simulation_cfg = config.get("simulation", {})
    if not isinstance(simulation_cfg, dict):
        simulation_cfg = {}

    top_level_cfg = config.get("stress_reward")
    if isinstance(top_level_cfg, dict):
        settings["system"] = deep_update(settings["system"], top_level_cfg.get("system") or {})
        if "enabled" in top_level_cfg:
            settings["enabled"] = bool(top_level_cfg.get("enabled"))
        if "backward_rounds" in top_level_cfg:
            settings["backward_rounds"] = int(top_level_cfg.get("backward_rounds"))

    simulation_sr_cfg = simulation_cfg.get("stress_reward")
    if isinstance(simulation_sr_cfg, dict):
        settings["system"] = deep_update(settings["system"], simulation_sr_cfg.get("system") or {})
        if "enabled" in simulation_sr_cfg:
            settings["enabled"] = bool(simulation_sr_cfg.get("enabled"))
        if "backward_rounds" in simulation_sr_cfg:
            settings["backward_rounds"] = int(simulation_sr_cfg.get("backward_rounds"))

    if "stress_reward_enabled" in config:
        settings["enabled"] = bool(config.get("stress_reward_enabled"))
    if "stress_reward_enabled" in simulation_cfg:
        settings["enabled"] = bool(simulation_cfg.get("stress_reward_enabled"))
    if "stress_reward_annotation" in config:
        settings["enabled"] = bool(config.get("stress_reward_annotation"))
    if "stress_reward_annotation" in simulation_cfg:
        settings["enabled"] = bool(simulation_cfg.get("stress_reward_annotation"))

    if settings["backward_rounds"] < 0:
        settings["backward_rounds"] = 24

    return settings


class Agent:
    """Name kept so that private names (``__clean_text``) mangle as in the reference (``_Agent__clean_text``)."""

    def _normalize_post_text(self, text: str) -> str:
        if not text:
            return ""
        return re.sub(r"\s+", " ", text.strip().lower())

    def _normalize_comment_text(self, text: str) -> str:
        normalized = self._normalize_post_text(text)
        normalized = re.sub(r"[^\w\s]", "", normalized)
        return re.sub(r"\s+", " ", normalized).strip()

    def _comment_dedupe_key(self, text: str) -> str:
        normalized = self._normalize_comment_text(text)
        if not normalized:
            return ""
        return hashlib.sha1(normalized.encode("utf-8")).hexdigest()

    def _has_recent_identical_comment(self, tid: int, parent_post_id: int, text: str) -> bool:
        key = (_pid(tid), _pid(parent_post_id))
        normalized = self._normalize_comment_text(text)
        if not normalized:
            return False
        seen = self._recent_comments_by_round_parent.get(key, set())
        return normalized in seen

    def _record_recent_comment(self, tid: int, parent_post_id: int, text: str):
        key = (_pid(tid), _pid(parent_post_id))
        normalized = self._normalize_comment_text(text)
        if not normalized:
            return
        if key not in self._recent_comments_by_round_parent:
            self._recent_comments_by_round_parent[key] = set()
        self._recent_comments_by_round_parent[key].add(normalized)

    def _sentence_count(self, text: str) -> int:
        if not isinstance(text, str) or not text.strip():
            return 0
        chunks = re.split(r"[.!?]+", text)
        return len([c for c in chunks if re.search(r"\w", c or "")])

    def _trim_text_to_limits(self, text: str, *, max_chars: int, max_sentences: int) -> str:
        if not isinstance(text, str):
            return ""
        out = re.sub(r"\s+", " ", text).strip()
        if not out:
            return ""

        if max_sentences > 0:
            parts = [
                p.strip()
                for p in re.split(r"(?<=[.!?])\s+", out)
                if isinstance(p, str) and p.strip()
            ]
            if parts and len(parts) > max_sentences:
                out = " ".join(parts[:max_sentences]).strip()

        if max_chars > 0 and len(out) > max_chars:
            clipped = out[:max_chars].rstrip()
            if " " in clipped:
                clipped = clipped.rsplit(" ", 1)[0]
            out = clipped.strip() or out[:max_chars].strip()
        return out

    def _is_text_over_limits(self, text: str, *, max_chars: int, max_sentences: int) -> bool:
        if not isinstance(text, str):
            return False
        if max_chars > 0 and len(text) > max_chars:
            return True
        if max_sentences > 0 and self._sentence_count(text) > max_sentences:
            return True
        return False

    def _rewrite_text_to_limits(
        self,
        *,
        draft_text: str,
        mode: str,
        max_chars: int,
        max_sentences: int,
        context_text: str = "",
        interests=None,
    ) -> str:
        if not isinstance(self.prompts, dict):
            return draft_text or ""
        prompt = self.prompts.get("handler_reply_length_rewrite")
        if not isinstance(prompt, str) or not prompt.strip():
            return draft_text or ""

        cfg = self._get_llm_config_for_write_action()
        cfg["temperature"] = min(0.7, float(cfg.get("temperature", 0.6) or 0.6))
        cfg["max_tokens"] = int(max(120, min(280, max_chars)))
        interests = interests if isinstance(interests, list) else []

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=cfg,
            system_message=self.__effify(
                self.prompts.get(
                    "agent_roleplay_comments_share",
                    self.prompts.get("agent_roleplay_simple", ""),
                ),
                interests=interests,
            ),
            max_consecutive_auto_reply=1,
        )
        u2 = AssistantAgent(
            name="LengthRewrite",
            llm_config=cfg,
            system_message=self.__effify(self.prompts.get("handler_instructions", "")),
            max_consecutive_auto_reply=0,
        )

        rewritten = ""
        try:
            u2.initiate_chat(
                u1,
                message=self.__effify(
                    prompt,
                    mode=str(mode or "comment"),
                    draft_text=(draft_text or "").strip(),
                    max_chars=int(max_chars),
                    max_sentences=int(max_sentences),
                    context_text=self._memory_truncate(context_text or "", 1600),
                ),
                silent=True,
                max_turns=1,
            )
            rewritten = self._extract_generated_chat_content(
                u2,
                u1,
                prompt_hint=prompt,
                skip_emotion_like=True,
            )
        except Exception:
            rewritten = ""
        finally:
            try:
                u1.reset()
                u2.reset()
            except Exception:
                pass

        rewritten = self.__clean_text(rewritten)
        if not rewritten:
            return draft_text or ""
        return rewritten

    def _normalize_comment_for_repetition(self, text: str) -> str:
        norm = self._normalize_comment_text(text)
        return re.sub(r"\s+", " ", norm).strip()

    def _record_generated_comment(self, text: str):
        if not isinstance(text, str) or not text.strip():
            return
        norm = self._normalize_comment_for_repetition(text)
        if not norm:
            return
        self._recent_generated_comments.append(norm)
        max_keep = int(max(3, getattr(self, "anti_repetition_window_comments", 6) or 6))
        if len(self._recent_generated_comments) > max_keep:
            self._recent_generated_comments = self._recent_generated_comments[-max_keep:]

    def _looks_repetitive_comment(self, text: str) -> bool:
        if not getattr(self, "anti_repetition_enabled", True):
            return False
        if not isinstance(text, str) or not text.strip():
            return False
        norm = self._normalize_comment_for_repetition(text)
        if not norm:
            return False
        history = list(getattr(self, "_recent_generated_comments", []) or [])
        if not history:
            return False

        if norm in history:
            return True

        tokens = norm.split()
        prefix = " ".join(tokens[:6])
        for prev in history:
            prev_tokens = prev.split()
            prev_prefix = " ".join(prev_tokens[:6])
            if prefix and prefix == prev_prefix:
                return True
            overlap = set(tokens[:18]).intersection(set(prev_tokens[:18]))
            if len(overlap) >= 8:
                return True
        return False

    def _is_thread_duplicate(self, text: str, thread_posts: list) -> bool:
        """Check if the proposed comment is a near-duplicate of any recent comment in the same thread."""
        if not isinstance(text, str) or not text.strip():
            return False
        if not thread_posts:
            return False
        norm = self._normalize_comment_for_repetition(text)
        if not norm:
            return False
        tokens = norm.split()
        if len(tokens) < 2:
            return False
        # Check against the last N comments in the thread (most recent, not all)
        check_limit = min(len(thread_posts), 30)
        for p in thread_posts[-check_limit:]:
            try:
                other_text = (
                    str(p)
                    if isinstance(p, str)
                    else str(p.get("text", "") if isinstance(p, dict) else p)
                )
            except Exception:
                continue
            other_norm = self._normalize_comment_for_repetition(other_text)
            if not other_norm:
                continue
            if norm == other_norm:
                return True
            other_tokens = other_norm.split()
            # Check first-6-word prefix match
            if " ".join(tokens[:6]) == " ".join(other_tokens[:6]) and len(tokens[:6]) >= 3:
                return True
            # Check high token overlap (>= 60% of shorter text)
            if len(tokens) >= 4 and len(other_tokens) >= 4:
                overlap = set(tokens[:18]).intersection(set(other_tokens[:18]))
                threshold = min(8, int(0.6 * min(len(tokens[:18]), len(other_tokens[:18]))))
                if len(overlap) >= max(threshold, 4):
                    return True
        return False

    def _enforce_text_limits(
        self,
        *,
        text: str,
        mode: str,
        context_text: str = "",
        interests=None,
    ):
        out = self.__clean_text(text or "")
        if not getattr(self, "reply_length_enforcement_enabled", True):
            return out, {
                "mode": mode,
                "rewrite_used": False,
                "trim_fallback_used": False,
            }

        if str(mode) == "post":
            max_chars = int(getattr(self, "post_max_chars", 420) or 420)
            max_sentences = int(getattr(self, "post_max_sentences", 3) or 3)
        else:
            max_chars = int(getattr(self, "comment_max_chars", 220) or 220)
            max_sentences = int(getattr(self, "comment_max_sentences", 2) or 2)

        rewrite_used = False
        trim_fallback_used = False
        repetitive_flag = False

        over_limits = self._is_text_over_limits(
            out, max_chars=max_chars, max_sentences=max_sentences
        )
        if str(mode) == "comment":
            repetitive_flag = self._looks_repetitive_comment(out)

        rewrite_attempts = int(getattr(self, "reply_rewrite_max_attempts", 1) or 0)
        if (over_limits or repetitive_flag) and rewrite_attempts > 0:
            rewrite_used = True
            out = self._rewrite_text_to_limits(
                draft_text=out,
                mode=mode,
                max_chars=max_chars,
                max_sentences=max_sentences,
                context_text=context_text,
                interests=interests,
            )

        still_over = self._is_text_over_limits(
            out, max_chars=max_chars, max_sentences=max_sentences
        )
        still_repetitive = str(mode) == "comment" and self._looks_repetitive_comment(out)
        if (still_over or still_repetitive) and getattr(self, "reply_trim_fallback_enabled", True):
            trim_fallback_used = True
            out = self._trim_text_to_limits(out, max_chars=max_chars, max_sentences=max_sentences)
            if str(mode) == "comment" and self._looks_repetitive_comment(out):
                tokens = out.split()
                if len(tokens) > 8:
                    out = " ".join(tokens[2:]).strip()
                    out = self._trim_text_to_limits(
                        out, max_chars=max_chars, max_sentences=max_sentences
                    )

        meta = {
            "mode": str(mode or "comment"),
            "pre_chars": len(text or "") if isinstance(text, str) else 0,
            "post_chars": len(out or ""),
            "pre_sentences": self._sentence_count(text or ""),
            "post_sentences": self._sentence_count(out or ""),
            "max_chars": max_chars,
            "max_sentences": max_sentences,
            "rewrite_used": bool(rewrite_used),
            "trim_fallback_used": bool(trim_fallback_used),
            "repetitive_input": bool(repetitive_flag),
        }
        return out, meta

    def _parse_structured_post_text(self, text: str):
        if not isinstance(text, str):
            return "", ""
        raw = text.strip()
        if not raw:
            return "", ""

        match = re.match(
            r"^[\*_]{0,2}(TITLE|TITTLE|TITEL)\s*:\s*",
            raw,
            flags=re.IGNORECASE,
        )
        if match:
            remaining = raw[match.end() :]
            lines = remaining.split("\n", 1)
            title = re.sub(r"[\*_]{1,2}$", "", lines[0]).strip()
            body = lines[1].lstrip() if len(lines) > 1 else ""
        else:
            title = ""
            body = raw
            blocks = re.split(r"\n\s*\n", raw, maxsplit=1)
            if len(blocks) > 1:
                title = blocks[0].strip()
                body = blocks[1].lstrip()

        body = re.sub(
            r"^[\*_]{0,2}(TITLE|TITTLE|TITEL)\s*:\s*",
            "",
            body,
            flags=re.IGNORECASE,
        ).lstrip()
        return title.strip(), body.strip()

    def _validate_structured_post_text(self, text: str):
        engine = self._memory_get_external_engine()
        if engine is None or not hasattr(engine, "validate_structured_post_text"):
            return self._validate_structured_post_text_legacy(text)
        return engine.validate_structured_post_text(text)

    def _validate_structured_post_text_legacy(self, text: str):
        title, body = self._parse_structured_post_text(text)
        valid = True
        reasons = []

        if not title:
            valid = False
            reasons.append("missing_title")
        if not body:
            valid = False
            reasons.append("missing_body")
        if title and body and title.strip().lower() == body.strip().lower():
            valid = False
            reasons.append("title_body_identical")
        if body and self._is_text_over_limits(
            body,
            max_chars=int(getattr(self, "post_max_chars", 420) or 420),
            max_sentences=int(getattr(self, "post_max_sentences", 3) or 3),
        ):
            valid = False
            reasons.append("body_over_limits")

        return {
            "valid": bool(valid),
            "title": title,
            "body": body,
            "reasons": reasons,
        }

    def _repair_structured_post_text(self, draft_text: str, interests=None):
        if not isinstance(self.prompts, dict):
            return draft_text or ""
        prompt = self.prompts.get("handler_post_structure_repair")
        if not isinstance(prompt, str) or not prompt.strip():
            return draft_text or ""

        interests = interests if isinstance(interests, list) else []
        cfg = self._get_llm_config_for_write_action()
        cfg["temperature"] = min(0.5, float(cfg.get("temperature", 0.6) or 0.6))
        cfg["max_tokens"] = int(max(200, min(420, getattr(self, "post_max_chars", 420) or 420)))

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=cfg,
            system_message=self.__effify(
                self.prompts.get("agent_roleplay", self.prompts.get("agent_roleplay_simple", "")),
                interests=interests,
            ),
            max_consecutive_auto_reply=1,
        )
        u2 = AssistantAgent(
            name="PostRepair",
            llm_config=cfg,
            system_message=self.__effify(self.prompts.get("handler_instructions", "")),
            max_consecutive_auto_reply=0,
        )

        rewritten = ""
        try:
            u2.initiate_chat(
                u1,
                message=self.__effify(
                    prompt,
                    draft_text=(draft_text or "").strip(),
                    interests=interests,
                    max_chars=int(getattr(self, "post_max_chars", 420) or 420),
                    max_sentences=int(getattr(self, "post_max_sentences", 3) or 3),
                ),
                silent=True,
                max_turns=1,
            )
            rewritten = self._extract_generated_chat_content(
                u2,
                u1,
                prompt_hint=prompt,
                skip_emotion_like=True,
            )
        except Exception:
            rewritten = ""
        finally:
            try:
                u1.reset()
                u2.reset()
            except Exception:
                pass

        rewritten = self.__clean_text(rewritten)
        return rewritten or (draft_text or "")

    def _build_comment_client_action_id(self, tid: int, parent_post_id: int, text: str) -> str:
        dedupe_key = self._comment_dedupe_key(text)
        run_id = str(getattr(self, "memory_run_id", "") or "no_run")
        base = f"{run_id}|{_pid(self.user_id)}|{_pid(tid)}|{_pid(parent_post_id)}|{dedupe_key}"
        digest = hashlib.sha1(base.encode("utf-8")).hexdigest()
        return f"cmt_{digest[:40]}"

    def _is_recent_duplicate(self, text: str) -> bool:
        norm = self._normalize_post_text(text)
        return norm in self._recent_posts

    def __record_post(self, text: str):
        norm = self._normalize_post_text(text)
        if not norm:
            return
        self._recent_posts.append(norm)
        # Keep only the last N posts to bound memory
        if len(self._recent_posts) > 50:
            self._recent_posts = self._recent_posts[-50:]

    def __effify(self, non_f_str: str, **kwargs):
        """
        Effify the string.

        :param non_f_str: the string to effify
        :param kwargs: the keyword arguments
        :return: the effified string
        """
        # Ensure both interest and interests variables are available in context
        # to handle any template that might use either one
        if "interests" in kwargs and "interest" not in kwargs:
            kwargs["interest"] = kwargs["interests"]
        elif "interest" in kwargs and "interests" not in kwargs:
            kwargs["interests"] = kwargs["interest"]
        elif "interest" not in kwargs and "interests" not in kwargs:
            kwargs["interest"] = []
            kwargs["interests"] = []

        kwargs["self"] = prompt_store.localize(
            self
        )  # profile values in the prompt language (English: self)
        if "website" in kwargs:
            kwargs["website"] = prompt_store.localize(kwargs["website"])
        if "action" in kwargs:
            kwargs["action"] = prompt_store.localize_value("action", kwargs["action"])
        # The persona clause is a closed field; prompts saved with the old marker keep working.
        non_f_str = non_f_str.replace(
            "{self._custom_features_persona_clause()}", "{custom_features_clause}"
        )
        kwargs.setdefault("custom_features_clause", self._custom_features_persona_clause())
        rendered = prompt_store.render(non_f_str, **kwargs)
        if isinstance(rendered, str):
            rendered = f"{rendered.rstrip()}\n\n{NO_EM_EN_DASH_PROMPT_RULE}"
        return rendered

    def _custom_features_persona_clause(self):
        custom_features = dict(getattr(self, "custom_features", {}) or {})
        if not custom_features:
            return ""
        parts = []
        for key in sorted(custom_features.keys(), key=lambda value: str(value).lower()):
            label = str(key).strip()
            if not label:
                continue
            raw_value = custom_features.get(key)
            value = str(raw_value).strip() if raw_value is not None else ""
            parts.append(f"{label}: {value}" if value else label)
        if not parts:
            return ""
        return prompt_store.prompt("custom_features_persona", details="; ".join(parts))

    def _augment_roleplay_prompt_with_custom_features(self, prompt):
        marker = "{custom_features_clause}"
        if not isinstance(prompt, str) or marker in prompt:
            return prompt
        return f"{prompt.rstrip()}\n\n{marker}"

    def _handler_auto_reply_turns(self):
        return 1 if getattr(self, "emotion_annotation_enabled", True) else 0

    def _extract_optional_emotion_eval(self, chat_owner, peer_agent):
        if not getattr(self, "emotion_annotation_enabled", True):
            return ""
        emotion_raw = self._extract_emotion_chat_content(chat_owner, peer_agent)
        return self.__clean_emotion(emotion_raw)

    def __extract_components(self, text, c_type="hashtags"):
        """
        Extract the components from the text.

        :param text: the text to extract the components from
        :param c_type: the component type
        :return: the extracted components
        """
        # Define the regex pattern
        if c_type == "hashtags":
            pattern = re.compile(HASHTAG_PATTERN)
        elif c_type == "mentions":
            pattern = re.compile(r"@\w+")
        else:
            return []
        # Find all matches in the input text
        hashtags = pattern.findall(text)
        return hashtags

    def _is_prompt_scaffold(self, text_value):
        text = str(text_value or "").strip()
        if not text:
            return False
        normalized = re.sub(r"\s+", " ", text).strip().lower()
        if not normalized:
            return False
        for pattern in _PROMPT_SCAFFOLD_PATTERNS:
            try:
                if pattern.search(normalized):
                    return True
            except Exception:
                continue
        return False

    def _strip_prompt_scaffold(self, text_value):
        if not isinstance(text_value, str):
            return ""

        lines = []
        for raw_line in text_value.splitlines():
            line = raw_line.strip()
            if not line:
                if lines and lines[-1] != "":
                    lines.append("")
                continue
            if self._is_prompt_scaffold(line):
                continue
            if line.lower().startswith("previous bad attempt:"):
                continue
            lines.append(raw_line)

        cleaned = "\n".join(lines).strip()
        if cleaned and self._is_prompt_scaffold(cleaned):
            return ""
        return cleaned

    def _looks_like_emotion_payload(self, text_value):
        text = str(text_value or "").strip()
        if not text:
            return False
        normalized = text.lower().strip()
        if "no emotions were found" in normalized:
            return True
        if "annotated sentence" in normalized and "emotion" in normalized:
            return True
        allowed = {str(e).strip().lower() for e in (self.emotions or []) if str(e).strip()}
        if not allowed:
            return False

        # Short label dumps like "anger, disgust" or multiline label lists
        # should never be treated as generated post/comment text.
        compact_tokens = [t for t in re.split(r"[\s,\[\]\(\)\{\}:;,.!?\n\r\t]+", normalized) if t]
        emotion_tokens = [t for t in compact_tokens if t in allowed]
        non_emotion_tokens = [t for t in compact_tokens if t not in allowed]
        if len(emotion_tokens) >= 2 and len(non_emotion_tokens) <= 4:
            return True

        # Catch verbose handler-style analysis outputs such as:
        # "Here are the emotions identified in the text using the GoEmotions taxonomy..."
        # Those are annotation payloads and must never be reused as post/comment text.
        raw_tokens = [t for t in re.split(r"[\s,\[\]\(\)\{\}:;,.!?\n\r\t]+", normalized) if t]
        marker_tokens = {
            "emotion",
            "emotions",
            "emotionlist",
            "emotion_list",
            "detected",
            "elicited",
            "selected",
            "output",
            "result",
            "results",
            "identified",
            "identify",
            "annotation",
            "annotate",
            "taxonomy",
            "goemotions",
            "text",
        }
        emotion_token_count = sum(1 for t in raw_tokens if t in allowed)
        marker_token_count = sum(1 for t in raw_tokens if t in marker_tokens)
        if emotion_token_count >= 1 and marker_token_count >= 2:
            return True

        lines = [line.strip(" -*\t") for line in re.split(r"[\n\r]+", text) if line.strip()]
        line_starts_with_emotion = 0
        for line in lines:
            first = re.split(r"[\s,:;.!?()\[\]\{\}-]+", line.lower().strip(), maxsplit=1)[0]
            if first in allowed:
                line_starts_with_emotion += 1
        if len(lines) >= 2 and line_starts_with_emotion >= 2:
            return True

        clauses = [
            clause.strip()
            for clause in re.split(r"(?<=[.!?])\s+|\n+", normalized)
            if clause.strip()
        ]
        clause_starts_with_emotion = 0
        for clause in clauses:
            first = re.split(r"[\s,:;.!?()\[\]\{\}-]+", clause, maxsplit=1)[0]
            if first in allowed:
                clause_starts_with_emotion += 1
        if len(clauses) >= 3 and clause_starts_with_emotion >= 3:
            return True

        if emotion_token_count >= 2 and len(non_emotion_tokens) <= 6:
            return True

        normalized = re.sub(
            r"\b(emotion|emotions|emotionlist|emotion_list|detected|elicited|selected|output|result|results)\b",
            " ",
            normalized,
        )
        normalized = normalized.replace("-", " ")
        tokens = [t for t in re.split(r"[\s,\[\]\(\)\{\}:;,.]+", normalized) if t]
        if not tokens or len(tokens) > 12:
            return False
        if not all(t in allowed for t in tokens):
            return False

        # Treat compact label wrappers like "Emotion: joy" or "Emotions [joy, sad]"
        # as emotion payloads too, not as generated post/comment text.
        raw_tokens = [t for t in re.split(r"[\s,\[\]\(\)\{\}:;,.]+", text.lower()) if t]
        non_emotion_tokens = [
            t
            for t in raw_tokens
            if t not in allowed
            and t
            not in {
                "emotion",
                "emotions",
                "emotionlist",
                "emotion_list",
                "detected",
                "elicited",
                "selected",
                "output",
                "result",
                "results",
            }
        ]
        return len(non_emotion_tokens) == 0

    def _extract_chat_messages(self, chat_owner, peer_agent):
        if chat_owner is None or peer_agent is None:
            return []
        try:
            messages = chat_owner.chat_messages.get(peer_agent, [])
            if isinstance(messages, list):
                return messages
        except Exception:
            pass
        try:
            messages = chat_owner.chat_messages[peer_agent]
            if isinstance(messages, list):
                return messages
        except Exception:
            pass
        return []

    def _extract_emotion_chat_content(self, chat_owner, peer_agent):
        messages = self._extract_chat_messages(chat_owner, peer_agent)
        for msg in reversed(messages):
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if self.__clean_emotion(content):
                return content.lower()

        try:
            last = chat_owner.last_message(peer_agent)
            if isinstance(last, dict):
                content = last.get("content")
                if isinstance(content, str):
                    return content.lower()
        except Exception:
            pass
        return ""

    def _extract_generated_chat_content(
        self,
        chat_owner,
        peer_agent,
        *,
        prompt_hint=None,
        skip_emotion_like=False,
    ):
        prompt_norm = re.sub(r"\s+", " ", str(prompt_hint or "").strip()).lower()
        messages = self._extract_chat_messages(chat_owner, peer_agent)

        for msg in reversed(messages):
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, str) or not content.strip():
                continue

            norm = re.sub(r"\s+", " ", content.strip()).lower()
            if prompt_norm and norm == prompt_norm:
                continue

            cleaned = self._strip_prompt_scaffold(content)
            if not cleaned:
                continue
            if skip_emotion_like and self._looks_like_emotion_payload(cleaned):
                continue
            return cleaned

        try:
            last = chat_owner.last_message(peer_agent)
            if isinstance(last, dict):
                content = last.get("content")
                if isinstance(content, str):
                    cleaned = self._strip_prompt_scaffold(content)
                    if cleaned and not (
                        skip_emotion_like and self._looks_like_emotion_payload(cleaned)
                    ):
                        return cleaned
        except Exception:
            pass
        return ""

    def _is_generated_text_usable(self, text_value):
        """
        Return True when generated content looks like publishable user text.

        This is the last-line guard after extraction. It rejects prompt scaffolds,
        emotion annotation payloads, and empty strings so a malformed handler
        turn cannot leak into a post/comment body.
        """
        if not isinstance(text_value, str):
            return False
        cleaned = self.__clean_text(text_value)
        if len(cleaned) < 3:
            return False
        if self._is_prompt_scaffold(cleaned):
            return False
        if self._looks_like_emotion_payload(cleaned):
            return False
        return True

    def __clean_emotion(self, text):
        try:
            emotion_eval = [
                e.strip()
                for e in text.replace("'", " ")
                .replace('"', " ")
                .replace("*", "")
                .replace(":", " ")
                .replace("[", " ")
                .replace("]", " ")
                .replace(",", " ")
                .split(" ")
                if e.strip() in self.emotions
            ]
        except:
            emotion_eval = []
        return emotion_eval

    def __clean_text(self, text):
        if not isinstance(text, str):
            return ""

        text = (
            text.split("##")[-1]
            .replace("@ ", "")
            .replace("  ", " ")
            .replace(" ,", ",")
            .replace("[", "")
            .replace("]", "")
            .replace("@,", "")
            .strip("()[]{}'")
            .lstrip()
        )
        text = self._strip_prompt_scaffold(text)
        text = self._strip_trailing_emotion_fragment(text)
        text = text.replace(f"@{self.name}", "")
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return text

    def _strip_trailing_emotion_fragment(self, text):
        cleaned = str(text or "").strip()
        if not cleaned:
            return ""

        allowed = {str(e).strip().lower() for e in (self.emotions or []) if str(e).strip()}
        if not allowed:
            return cleaned

        match = re.search(r"(\s*[\(\[]?\s*[a-z ,]+)\s*$", cleaned, re.IGNORECASE)
        if not match:
            return cleaned

        suffix = match.group(1).strip("()[] \t\r\n").lower()
        if not suffix:
            return cleaned

        tokens = [tok for tok in re.split(r"[\s,]+", suffix) if tok]
        if tokens and all(tok in allowed for tok in tokens):
            return cleaned[: match.start(1)].rstrip(" -–,;:(").rstrip()
        return cleaned

    def _forum_basic_text_quality(self, text: str, *, depth: int = 1):
        raw = re.sub(r"\s+", " ", str(text or "").strip())
        norm = self._normalize_comment_for_repetition(raw)
        tokens = norm.split() if norm else []
        stop = {
            "a",
            "an",
            "and",
            "are",
            "as",
            "at",
            "be",
            "but",
            "by",
            "for",
            "from",
            "get",
            "got",
            "had",
            "has",
            "have",
            "he",
            "her",
            "hers",
            "him",
            "his",
            "i",
            "if",
            "in",
            "into",
            "is",
            "it",
            "its",
            "just",
            "like",
            "me",
            "my",
            "of",
            "on",
            "or",
            "our",
            "ours",
            "really",
            "she",
            "so",
            "that",
            "the",
            "their",
            "them",
            "they",
            "this",
            "to",
            "too",
            "us",
            "was",
            "we",
            "were",
            "what",
            "when",
            "where",
            "who",
            "why",
            "will",
            "with",
            "would",
            "you",
            "your",
            "yours",
        }
        content_tokens = [tok for tok in tokens if len(tok) >= 3 and tok not in stop]
        lower_raw = raw.lower()

        challenge_patterns = [
            "how do you figure",
            "what makes you",
            "what makes that",
            "based on what",
            "why would",
            "why do you think",
            "how is",
            "what evidence",
            "what exactly",
            "what part of",
        ]
        is_question = "?" in raw
        is_direct_challenge = bool(
            any(pattern in lower_raw for pattern in challenge_patterns)
            or (
                is_question
                and any(
                    token in lower_raw for token in ["how ", "why ", "what ", "which ", "where "]
                )
            )
        )

        crowd_match = re.match(
            r"^(fans|people|everyone|they|viewers|audiences|folks|nobody)\s+"
            r"(will|wont|would|wouldnt|might|gonna|are|ll|could|should)\b",
            norm,
        )
        generic_crowd_reaction = bool(crowd_match)
        if not generic_crowd_reaction:
            generic_crowd_reaction = bool(
                re.search(
                    r"\b(fans|people|everyone|they|viewers|audiences|folks)\b.*\b"
                    r"(hyped|disappointed|upset|mad|like|love|hate|care)\b",
                    norm,
                )
                and len(content_tokens) <= 4
            )

        low_substance = False
        if int(depth or 0) > 0 and not is_direct_challenge:
            low_substance = bool(
                len(raw) < 40
                or len(tokens) < 7
                or len(content_tokens) < 3
                or generic_crowd_reaction
            )

        crowd_subject = crowd_match.group(1) if crowd_match else ""
        return {
            "raw_text": raw,
            "normalized_text": norm,
            "char_count": len(raw),
            "token_count": len(tokens),
            "content_token_count": len(content_tokens),
            "is_question": bool(is_question),
            "is_direct_challenge": bool(is_direct_challenge),
            "generic_crowd_reaction": bool(generic_crowd_reaction),
            "crowd_subject": crowd_subject,
            "low_substance": bool(low_substance),
        }

    def _forum_texts_are_redundant(self, left_text: str, right_text: str) -> bool:
        left_norm = self._normalize_comment_for_repetition(left_text)
        right_norm = self._normalize_comment_for_repetition(right_text)
        if not left_norm or not right_norm:
            return False
        if left_norm == right_norm:
            return True
        left_tokens = left_norm.split()
        right_tokens = right_norm.split()
        if len(left_tokens) >= 4 and len(right_tokens) >= 4:
            if " ".join(left_tokens[:4]) == " ".join(right_tokens[:4]):
                return True
        overlap = set(left_tokens[:18]).intersection(set(right_tokens[:18]))
        threshold = min(6, int(0.6 * min(len(left_tokens[:18]), len(right_tokens[:18]))))
        return len(overlap) >= max(threshold, 4)

    def _analyze_forum_reply_target(
        self,
        node: dict,
        depth: int,
        *,
        thread_root_id: int = None,
        node_by_id=None,
        children_by_parent=None,
        ordered_nodes=None,
        ordered_index=None,
    ):
        node = node or {}
        node_by_id = node_by_id or {}
        children_by_parent = children_by_parent or {}
        ordered_nodes = ordered_nodes or []
        ordered_index = ordered_index or {}

        try:
            post_id = _pid(node.get("post_id"))
        except Exception:
            post_id = None
        parent_post_id = node.get("comment_to", -1)
        try:
            parent_post_id = _pid(parent_post_id) if parent_post_id not in (None, "") else -1
        except Exception:
            parent_post_id = -1

        basic = self._forum_basic_text_quality(node.get("text", ""), depth=depth)
        nearby_seen = set()
        nearby_nodes = []

        def _append_nearby(candidate):
            if not isinstance(candidate, dict):
                return
            try:
                cand_id = _pid(candidate.get("post_id"))
            except Exception:
                cand_id = None
            if cand_id is None or cand_id == post_id or cand_id in nearby_seen:
                return
            nearby_seen.add(cand_id)
            nearby_nodes.append(candidate)

        if parent_post_id not in (-1, None):
            _append_nearby(node_by_id.get(parent_post_id))
            for child_id in children_by_parent.get(parent_post_id, []):
                _append_nearby(node_by_id.get(child_id))

        idx = ordered_index.get(post_id)
        if idx is not None:
            start = max(0, int(idx) - 4)
            for near_node in ordered_nodes[start : int(idx)]:
                _append_nearby(near_node)

        nearby_low_substance_count = 0
        redundant_match_count = 0
        for near_node in nearby_nodes:
            near_depth = 1
            try:
                near_pid = _pid(near_node.get("post_id"))
            except Exception:
                near_pid = None
            if (
                near_pid is not None
                and thread_root_id is not None
                and near_pid == _pid(thread_root_id)
            ):
                near_depth = 0
            near_basic = self._forum_basic_text_quality(near_node.get("text", ""), depth=near_depth)
            if not near_basic.get("low_substance"):
                continue
            nearby_low_substance_count += 1
            same_crowd_frame = bool(
                basic.get("generic_crowd_reaction")
                and near_basic.get("generic_crowd_reaction")
                and basic.get("crowd_subject")
                and basic.get("crowd_subject") == near_basic.get("crowd_subject")
            )
            if same_crowd_frame or self._forum_texts_are_redundant(
                basic.get("normalized_text", ""),
                near_basic.get("normalized_text", ""),
            ):
                redundant_match_count += 1

        redundant_branch = bool(basic.get("low_substance") and redundant_match_count >= 2)
        basic.update(
            {
                "post_id": post_id,
                "parent_post_id": parent_post_id,
                "reply_depth": int(depth or 0),
                "redundant_branch": redundant_branch,
                "nearby_low_substance_count": int(nearby_low_substance_count),
                "redundant_match_count": int(redundant_match_count),
            }
        )
        return basic

    def _filter_forum_browse_candidates(
        self,
        candidates,
        *,
        thread_root_id: int,
        node_by_id,
        children_by_parent,
        ordered_nodes,
        ordered_index,
    ):
        filtered = []
        stats = {
            "filtered_low_substance_candidates": 0,
            "filtered_redundant_candidates": 0,
        }
        try:
            root_id = _pid(thread_root_id) if thread_root_id is not None else None
        except Exception:
            root_id = None

        for candidate in candidates or []:
            node = candidate.get("node") or {}
            try:
                post_id = _pid(node.get("post_id"))
            except Exception:
                post_id = None
            depth = candidate.get("depth")
            if depth is None and post_id is not None:
                depth = ordered_index.get(post_id, 0)
            quality_meta = self._analyze_forum_reply_target(
                node,
                int(depth or 0),
                thread_root_id=root_id,
                node_by_id=node_by_id,
                children_by_parent=children_by_parent,
                ordered_nodes=ordered_nodes,
                ordered_index=ordered_index,
            )
            candidate["quality_meta"] = quality_meta

            is_root = bool(root_id is not None and post_id == root_id)
            if not is_root and quality_meta.get("redundant_branch"):
                stats["filtered_redundant_candidates"] += 1
                continue
            if not is_root and quality_meta.get("low_substance"):
                stats["filtered_low_substance_candidates"] += 1
                continue
            filtered.append(candidate)

        return filtered, stats

    def _build_comment_style_options(
        self, *, reply_depth: int = 1, effective_affect_signal: dict = None
    ):
        effective = effective_affect_signal if isinstance(effective_affect_signal, dict) else {}
        is_high_affect = bool(effective.get("is_high_affect"))
        quick_styles_allowed = int(reply_depth or 0) <= 0
        styles = []
        if quick_styles_allowed:
            styles.extend(
                [
                    ("QUICK_AFFIRM", "Very short agreement/reaction (1-5 words)."),
                    ("QUICK_DISAGREE", "Very short confrontation or snarky dismissal (1-5 words)."),
                ]
            )
        styles.extend(
            [
                (
                    "QUESTION",
                    "Challenging question that pressures evidence or expertise (3-15 words).",
                ),
                ("MEDIUM_ENGAGE", prompt_store.get("base_agent__build_comment_style_options__1")),
                (
                    "PERSONAL_ANECDOTE",
                    "2-3 sentence personal anecdote tied to the argument; can still disagree.",
                ),
            ]
        )
        if getattr(self, "style_elaborate_enabled", False):
            styles.append(
                ("ELABORATE", "3-5 sentence text-criticism breakdown with sharper confrontation.")
            )
        if is_high_affect:
            tox_val = float(getattr(self, "toxicity_val", 0) or 0)
            if tox_val > 0.3:
                styles.append(("TROLL", "Hard trolling with insults and provocation."))
            elif tox_val > 0:
                styles.append(
                    ("TROLL_SOFT", "Mild sarcastic trolling that provokes without insults.")
                )
        return {
            "styles": styles,
            "style_names": [name for name, _ in styles],
            "quick_styles_allowed": bool(quick_styles_allowed),
        }

    def _forum_forced_skip_reason(self, target_quality: dict) -> str:
        if not isinstance(target_quality, dict):
            return ""
        if target_quality.get("low_substance") and target_quality.get("redundant_branch"):
            return "redundant_low_substance_branch"
        return ""

    def _format_forum_target_quality_hint(self, target_quality: dict) -> str:
        if not isinstance(target_quality, dict):
            return ""
        parts = []
        if target_quality.get("low_substance"):
            parts.append("Parent is short or generic.")
        if target_quality.get("generic_crowd_reaction"):
            parts.append("It reads like a vague crowd-reaction prediction.")
        if target_quality.get("redundant_branch"):
            parts.append("This branch already repeats the same weak point.")
        if target_quality.get("is_direct_challenge"):
            parts.append("The parent contains a specific challenge worth answering directly.")
        return " ".join(parts).strip()

    def _log_comment_style_selection(
        self,
        *,
        tid,
        post_id: int,
        thread_root_id: int,
        reply_depth: int,
        target_quality: dict,
        style_selection: dict,
    ):
        try:
            self._decision_log(
                {
                    "decision_type": "comment_style_selection",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "thread_root_id": _pid(thread_root_id) if thread_root_id is not None else None,
                    "reply_depth": int(reply_depth or 0),
                    "selected_style": style_selection.get("selected_style"),
                    "available_styles": style_selection.get("available_styles") or [],
                    "quick_styles_allowed": bool(style_selection.get("quick_styles_allowed")),
                    "low_substance_parent": bool((target_quality or {}).get("low_substance")),
                    "redundant_branch": bool((target_quality or {}).get("redundant_branch")),
                    "generic_reaction_parent": bool(
                        (target_quality or {}).get("generic_crowd_reaction")
                    ),
                    "forced_skip_reason": style_selection.get("forced_skip_reason") or "",
                }
            )
        except Exception:
            pass

    def _thread_browse_score(self, node: dict, depth: int, interests_lower: list):
        """Lightweight heuristic to shortlist interesting targets; final choice is LLM-driven."""
        try:
            if node.get("user_id") == getattr(self, "user_id", None):
                return -1e9
        except Exception:
            pass

        # Absolute depth limit: replying would create depth+1, so exclude if already at max.
        max_abs_depth = int(getattr(self, "max_absolute_reply_depth", 0) or 0)
        if max_abs_depth > 0 and depth >= max_abs_depth:
            return -1e9

        text = (node.get("text") or "").strip()
        if not text:
            return -1e9
        t = text.lower()

        score = 0.0

        # Questions and invitations to respond.
        if "?" in t:
            score += 1.0
        if any(
            w in t for w in ["anyone else", "thoughts", "what do you think", "help", "why", "how"]
        ):
            score += 0.5

        # Conflict / engagement hooks.
        if any(
            w in t
            for w in [
                "actually",
                "no",
                "wrong",
                "but",
                "however",
                "agree",
                "disagree",
                "imo",
                "hot take",
            ]
        ):
            score += 0.5

        # Interest match (substring; crude but cheap).
        try:
            hits = 0
            for it in interests_lower:
                if it and it in t:
                    hits += 1
                    if hits >= 2:
                        break
            score += 2.0 * min(hits, 2)
        except Exception:
            pass

        # Existing engagement.
        try:
            rc = int(node.get("reaction_count") or 0)
            if rc > 0:
                score += float(min(2.0, np.log1p(rc)))
        except Exception:
            pass

        # Slight preference for replying to a comment (vs always replying to root).
        if depth >= 1:
            score += 0.2

        return score

    def _format_thread_browse_line(self, node: dict, depth: int, max_chars: int):
        username = (node.get("username") or "unknown").strip()
        text = (node.get("text") or "").strip()
        if max_chars and len(text) > max_chars:
            text = text[: max_chars - 3].rstrip() + "..."
        indent = "  " * max(0, int(depth))
        try:
            pid = _pid(node.get("post_id"))
        except Exception:
            pid = node.get("post_id")
        return f"{indent}- (id {pid}) @{username}: {text}"

    def _thread_tree_dfs_order(self, posts: list, thread_root_id: int):
        """
        Build a deterministic DFS traversal order from a flat post list.

        Returns a list of tuples: (node_dict, depth)
        """
        by_id = {}
        order_ids = []
        for p in posts or []:
            try:
                pid = _pid(p.get("post_id"))
            except Exception:
                continue
            if pid in by_id:
                continue
            by_id[pid] = p
            order_ids.append(pid)

        root_id = _pid(thread_root_id) if thread_root_id is not None else None
        if root_id is None:
            root_id = order_ids[0] if order_ids else None
        if root_id is None:
            return []

        children = {}
        for pid in order_ids:
            if pid == root_id:
                continue
            parent = by_id.get(pid, {}).get("comment_to", None)
            if parent in (-1, None):
                parent = root_id
            try:
                parent = _pid(parent)
            except Exception:
                parent = root_id
            if parent not in by_id and parent != root_id:
                parent = root_id
            children.setdefault(parent, []).append(pid)

        # Ensure deterministic ordering: children follow the DB order (Post.id asc).
        visited = set()
        out = []

        def dfs(cur_id: int, depth: int):
            if cur_id in visited:
                return
            visited.add(cur_id)
            node = by_id.get(cur_id)
            if node is not None:
                out.append((node, depth))
            for child_id in children.get(cur_id, []):
                dfs(child_id, depth + 1)

        dfs(root_id, 0)

        # Include any stragglers (e.g., if we hit a partial limit).
        for pid in order_ids:
            if pid not in visited:
                node = by_id.get(pid)
                if node is not None:
                    out.append((node, 0))

        return out

    def _build_thread_analysis_maps(self, posts: list, thread_root_id: int):
        node_by_id = {}
        children_by_parent = {}

        try:
            root_id = _pid(thread_root_id) if thread_root_id is not None else None
        except Exception:
            root_id = None

        for p in posts or []:
            try:
                pid = _pid((p or {}).get("post_id"))
            except Exception:
                continue
            if pid in node_by_id:
                continue
            node_by_id[pid] = p

        for pid, node in node_by_id.items():
            if root_id is not None and pid == root_id:
                continue
            parent = node.get("comment_to", root_id)
            if parent in (-1, None):
                parent = root_id
            try:
                parent = _pid(parent) if parent is not None else root_id
            except Exception:
                parent = root_id
            if parent not in node_by_id and parent != root_id:
                parent = root_id
            children_by_parent.setdefault(parent, []).append(pid)

        ordered_pairs = self._thread_tree_dfs_order(posts, thread_root_id)
        ordered_nodes = []
        ordered_index = {}
        depth_by_post_id = {}
        for idx, (node, depth) in enumerate(ordered_pairs):
            try:
                pid = _pid((node or {}).get("post_id"))
            except Exception:
                continue
            ordered_nodes.append(node)
            ordered_index[pid] = idx
            depth_by_post_id[pid] = int(depth)

        return {
            "node_by_id": node_by_id,
            "children_by_parent": children_by_parent,
            "ordered_pairs": ordered_pairs,
            "ordered_nodes": ordered_nodes,
            "ordered_index": ordered_index,
            "depth_by_post_id": depth_by_post_id,
        }

    def _parse_choice_number(self, response: str, *, min_choice: int, max_choice: int):
        """
        Parse first standalone integer token from LLM output and validate bounds.
        """
        if not isinstance(response, str):
            return None
        if min_choice > max_choice:
            return None

        match = re.search(r"\b(\d+)\b", response)
        if not match:
            return None

        try:
            choice = int(match.group(1))
        except Exception:
            return None

        if choice < int(min_choice) or choice > int(max_choice):
            return None
        return choice

    def _select_comment_style(
        self,
        conv: str,
        interests: list,
        *,
        reply_depth: int = 1,
        target_quality: dict = None,
        return_metadata: bool = False,
        memory_cues_block: str = "",
        memory_scope: str = "none",
        memory_callback_hint: str = "",
        memory_argument_hint: str = "",
        memory_tone_hint: str = "",
        high_affect_flags: str = "",
        recalled_memories_block: str = "",
        memory_usage_requirement: str = "",
        effective_affect_signal: dict = None,
        proactive_affect_block: str = "",
    ):
        """
        Select comment style using LLM based on persona and context.

        :param conv: the conversation text
        :param interests: agent's interests
        :return: selected style name by default, or metadata dict when return_metadata=True
        """
        style_catalog = self._build_comment_style_options(
            reply_depth=reply_depth,
            effective_affect_signal=effective_affect_signal,
        )
        all_styles = style_catalog.get("styles") or []
        available_style_names = style_catalog.get("style_names") or []
        quick_styles_allowed = bool(style_catalog.get("quick_styles_allowed"))
        target_quality_hint = self._format_forum_target_quality_hint(target_quality)

        def _finalize(selected_style: str, forced_skip_reason: str = ""):
            payload = {
                "selected_style": selected_style,
                "available_styles": available_style_names,
                "quick_styles_allowed": quick_styles_allowed,
                "forced_skip_reason": forced_skip_reason,
            }
            if return_metadata:
                return payload
            return selected_style

        # Check if style selection prompt exists
        if "style_select_comment" not in self.prompts:
            fallback = random.choice(all_styles)[0] if all_styles else "SKIP"
            return _finalize(fallback)

        # Get parent comment snippet for context (expanded to 500 chars)
        parent_snippet = conv[-500:] if len(conv) > 500 else conv

        # Format interests as comma-separated string
        interests_str = ", ".join(interests) if interests else "general topics"

        # Shuffle to avoid primacy bias
        shuffled_styles = all_styles.copy()
        random.shuffle(shuffled_styles)

        # Build numbered styles list for prompt (1-6 instead of names)
        styles_list = "\n".join(
            [f"{i+1}. {desc}" for i, (name, desc) in enumerate(shuffled_styles)]
        )

        style_config = self.llm_config.copy()
        style_config["temperature"] = 0.7

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=style_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name="StyleSelector",
            llm_config=style_config,
            system_message=prompt_store.get("base_agent__select_comment_style__1"),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=self.__effify(
                self.prompts["style_select_comment"],
                parent_snippet=parent_snippet,
                interests_str=interests_str,
                styles_list=styles_list,
                num_styles=str(len(shuffled_styles)),
                memory_cues_block=memory_cues_block or "",
                memory_scope=memory_scope or "none",
                memory_callback_hint=memory_callback_hint or "",
                memory_argument_hint=memory_argument_hint or "",
                memory_tone_hint=memory_tone_hint or "",
                high_affect_flags=high_affect_flags or "",
                recalled_memories_block=recalled_memories_block or "",
                memory_usage_requirement=memory_usage_requirement or "",
                proactive_affect_block=proactive_affect_block or "",
                target_quality_hint=target_quality_hint or "",
            ),
            silent=True,
            max_turns=1,
        )

        response = u1.chat_messages[u2][-1]["content"].strip()

        choice = self._parse_choice_number(
            response,
            min_choice=0,
            max_choice=len(shuffled_styles),
        )
        if choice is not None:
            if choice == 0:
                return _finalize("SKIP")
            return _finalize(shuffled_styles[choice - 1][0])

        # Random fallback if no valid number found
        fallback = random.choice(all_styles)[0] if all_styles else "SKIP"
        return _finalize(fallback)

    def _extract_report_type(self, text):
        if not isinstance(text, str):
            return None
        tokens = set(re.findall(r"[A-Z_]+", text.upper()))
        if "REPORT_TOXIC" in tokens or ("REPORT" in tokens and "TOXIC" in tokens):
            return "toxic"
        if "REPORT_OFFENSIVE" in tokens or ("REPORT" in tokens and "OFFENSIVE" in tokens):
            return "offensive"
        return None

    def _decide_report_type(self, post_text):
        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name="ModeratorHandler",
            llm_config=self.llm_config,
            system_message=(prompt_store.get("base_agent__decide_report_type__1")),
            max_consecutive_auto_reply=0,
        )

        try:
            u2.initiate_chat(
                u1,
                message=(
                    prompt_store.prompt(
                        "base_agent__decide_report_type__2",
                        post_text=post_text,
                    )
                ),
                silent=True,
                max_turns=1,
            )
            text = (u1.chat_messages[u2][-1]["content"] or "").strip()
        except Exception:
            text = ""
        finally:
            u1.reset()
            u2.reset()

        return self._extract_report_type(text)

    def _memory_truncate(self, text: str, max_chars: int):
        if not isinstance(text, str):
            return ""
        if max_chars is None or max_chars <= 0:
            return text.strip()
        out = text.strip()
        if len(out) <= max_chars:
            return out
        return out[: max_chars - 3].rstrip() + "..."

    def __get_fresh_llm_config(self):
        """
        Get a fresh LLM config with a new random seed.

        AutoGen caches LLM responses based on the seed value. Using the same
        seed with identical prompts returns cached responses, causing duplicate
        content. This method creates a new config with a unique seed for each call.

        Returns:
            dict: A copy of llm_config with a new random seed
        """
        import copy

        fresh_config = copy.deepcopy(self.llm_config)
        fresh_config["seed"] = np.random.randint(0, 100000)
        return fresh_config

    @staticmethod
    def _decode_json_response(response, default=None):
        if default is None:
            default = {}
        try:
            return json.loads(response.__dict__["_content"].decode("utf-8"))
        except Exception:
            return default

    def _cold_start_opinion_value(self):
        params = (self.opinion_dynamics or {}).get("parameters") or {}
        mode = str(params.get("cold_start") or "neutral").strip().lower()
        if mode == "random":
            return float(np.random.random())
        if mode == "positive":
            return 0.75
        if mode == "negative":
            return 0.25
        if mode == "author":
            return None
        return 0.5

    def _ensure_opinion_map(self):
        if isinstance(self.opinions, dict) and self.opinions:
            return
        topics = self.interests if isinstance(self.interests, list) else []
        self.opinions = {
            str(topic): float(np.random.random()) for topic in topics if str(topic).strip()
        }

    @staticmethod
    def _normalize_stubborn_topics(raw_topics):
        if isinstance(raw_topics, dict):
            return {
                str(topic).strip()
                for topic, is_stubborn in raw_topics.items()
                if str(topic).strip() and bool(is_stubborn)
            }
        if isinstance(raw_topics, (list, tuple, set)):
            return {str(topic).strip() for topic in raw_topics if str(topic).strip()}
        return set()

    def _is_stubborn_topic(self, topic_name):
        return str(topic_name or "").strip() in getattr(self, "stubborn_topics", set())

    def _post_json_api(self, route, payload):
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        api_url = f"{self.base_url}/{route.lstrip('/')}"
        return post(api_url, headers=headers, data=json.dumps(payload))

    def _init_stress_reward_config(self, config):
        settings = _stress_reward_settings_from_config(config)
        self.stress_reward_settings = settings
        self.stress_reward_enabled = bool(settings.get("enabled", False))
        self.stress_reward_system = StressRewardSystem(settings.get("system") or {})
        self.stress_reward_churn_enabled = bool(self.stress_reward_system.churn_enabled())
        self.current_stress = 0.0
        self.current_reward = 0.0
        self.current_churn_probability = 0.0
        self.current_stress_reward = {"stress": 0.0, "reward": 0.0}
        self._current_stress_reward_activity_effect = {
            "action_multiplier": 1.0,
            "skip_probability": 0.0,
        }
        self.current_stress_reward_activity_multiplier = 1.0
        self.current_stress_reward_skip_probability = 0.0
        self._stress_reward_last_tid = None
        self.left_on = None

    @staticmethod
    def _stress_reward_clamp01(value):
        try:
            return max(0.0, min(1.0, float(value)))
        except Exception:
            return 0.0

    def refresh_stress_reward_state(self, tid, *, force=False, user_id=None):
        if not getattr(self, "stress_reward_enabled", False):
            return dict(getattr(self, "current_stress_reward", {"stress": 0.0, "reward": 0.0}))

        target_user_id = _pid(user_id if user_id is not None else getattr(self, "user_id", 0) or 0)
        if _no_id(target_user_id):
            return {"stress": 0.0, "reward": 0.0}

        tid_int = _pid(tid)
        if (
            not force
            and user_id is None
            and getattr(self, "_stress_reward_last_tid", None) == tid_int
        ):
            return dict(getattr(self, "current_stress_reward", {"stress": 0.0, "reward": 0.0}))

        try:
            state = self.stress_reward_system.compute_current_stress_reward(
                base_url=self.base_url.rstrip("/"),
                agent_id=str(target_user_id),
                current_tid=str(tid_int),
                backward_rounds=int(self.stress_reward_settings.get("backward_rounds", 24)),
            )
        except Exception as exc:
            logging.warning("stress/reward refresh failed for user %s: %s", target_user_id, exc)
            state = {"stress": 0.0, "reward": 0.0}

        normalized = {
            "stress": self._stress_reward_clamp01(state.get("stress", 0.0)),
            "reward": self._stress_reward_clamp01(state.get("reward", 0.0)),
        }
        if user_id is None or target_user_id == getattr(self, "user_id", None):
            self.current_stress = normalized["stress"]
            self.current_reward = normalized["reward"]
            self.current_stress_reward = dict(normalized)
            self._stress_reward_last_tid = tid_int
        return normalized

    def current_stress_reward_churn_probability(self, tid, *, force=False):
        if not getattr(self, "stress_reward_enabled", False):
            return 0.0
        if not getattr(self, "stress_reward_churn_enabled", False):
            return 0.0

        state = self.refresh_stress_reward_state(tid, force=force)
        try:
            probability = float(
                self.stress_reward_system.compute_churn_probability(
                    current_stress=state.get("stress", 0.0),
                    current_reward=state.get("reward", 0.0),
                )
            )
        except Exception as exc:
            logging.warning("stress/reward churn probability failed: %s", exc)
            probability = 0.0
        probability = self._stress_reward_clamp01(probability)
        self.current_churn_probability = probability
        return probability

    def current_stress_reward_activity_effect(self, tid, *, force=False):
        if not getattr(self, "stress_reward_enabled", False):
            effect = {"action_multiplier": 1.0, "skip_probability": 0.0}
            self._current_stress_reward_activity_effect = dict(effect)
            self.current_stress_reward_activity_multiplier = 1.0
            self.current_stress_reward_skip_probability = 0.0
            return effect

        if not bool(getattr(self.stress_reward_system, "activity_impact_enabled", lambda: True)()):
            effect = {"action_multiplier": 1.0, "skip_probability": 0.0}
            self._current_stress_reward_activity_effect = dict(effect)
            self.current_stress_reward_activity_multiplier = 1.0
            self.current_stress_reward_skip_probability = 0.0
            return effect

        state = self.refresh_stress_reward_state(tid, force=force)
        try:
            effect = dict(
                self.stress_reward_system.compute_activity_effect(
                    current_stress=state.get("stress", 0.0),
                    current_reward=state.get("reward", 0.0),
                )
            )
        except Exception as exc:
            logging.warning("stress/reward activity effect failed: %s", exc)
            effect = {"action_multiplier": 1.0, "skip_probability": 0.0}

        action_multiplier = self._stress_reward_clamp01(effect.get("action_multiplier", 1.0))
        if action_multiplier <= 0.0:
            action_multiplier = 0.01
        skip_probability = self._stress_reward_clamp01(effect.get("skip_probability", 0.0))
        normalized = {
            "action_multiplier": action_multiplier,
            "skip_probability": skip_probability,
        }
        self._current_stress_reward_activity_effect = dict(normalized)
        self.current_stress_reward_activity_multiplier = action_multiplier
        self.current_stress_reward_skip_probability = skip_probability
        return normalized

    def evaluate_stress_reward_churn(self, tid, *, rng=None):
        if getattr(self, "left_on", None) is not None:
            return False
        probability = self.current_stress_reward_churn_probability(tid, force=True)
        if probability <= 0.0:
            return False
        draw = random.random() if rng is None else rng.random()
        if draw >= probability:
            return False
        try:
            self.churn_system(tid)
            self.left_on = _pid(tid)
            return True
        except Exception as exc:
            logging.warning("stress/reward churn action failed: %s", exc)
            return False

    @staticmethod
    def _stress_reward_extract_json_obj(raw_text):
        if isinstance(raw_text, dict):
            return raw_text
        if not isinstance(raw_text, str):
            return {}
        text = raw_text.strip()
        if not text:
            return {}
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            pass
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return {}
        try:
            data = json.loads(text[start : end + 1])
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _annotate_stress_reward_text(self, prompt_key, text, *, target_user_id=None):
        if not getattr(self, "stress_reward_enabled", False):
            return {}
        prompts = getattr(self, "prompts", {}) or {}
        system_prompt = prompts.get(prompt_key)
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            return {}
        annotator = AssistantAgent(
            name="StressRewardAnnotator",
            llm_config=self.llm_config,
            system_message=system_prompt,
            max_consecutive_auto_reply=1,
        )
        prompt = prompt_store.prompt(
            "base_agent__annotate_stress_reward_text__1",
            v1=getattr(self, "user_id", ""),
            v2=target_user_id if target_user_id is not None else "",
            text=text,
        )
        try:
            response = annotator._generate_reply(prompt)
        except Exception as exc:
            logging.warning("stress/reward annotation failed: %s", exc)
            return {}
        data = self._stress_reward_extract_json_obj(response)
        tone = str(data.get("tone") or "").strip().lower()
        return {
            "tone": tone,
            "directness": self._stress_reward_clamp01(data.get("directness", 1.0)),
            "support_strength": self._stress_reward_clamp01(data.get("support_strength", 0.0)),
        }

    def _persist_stress_reward_variations(self, target_user_id, tid, delta_payload, *, action=None):
        variations = []
        delta_stress = float(delta_payload.get("delta_stress", 0.0) or 0.0)
        delta_reward = float(delta_payload.get("delta_reward", 0.0) or 0.0)
        if abs(delta_stress) > 1e-9:
            variations.append({"variable": "stress", "value": delta_stress})
        if abs(delta_reward) > 1e-9:
            variations.append({"variable": "reward", "value": delta_reward})
        if not variations:
            return False
        response = self._post_json_api(
            "set_stress_reward_variations",
            {
                "user_id": _pid(target_user_id),
                "tid": _pid(tid),
                "variations": variations,
                "action": str(action).strip() if action is not None else None,
            },
        )
        payload = self._decode_json_response(response, default={})
        return str(payload.get("status")) == "200"

    def _apply_stress_reward_reaction(self, post_id, reaction_type, tid):
        if not getattr(self, "stress_reward_enabled", False):
            return False
        try:
            target_user_id, _ = self.get_username_from_post(_pid(post_id))
            target_user_id = _pid(target_user_id)
        except Exception:
            return False
        if _no_id(target_user_id) or target_user_id == getattr(self, "user_id", None):
            return False
        target_state = self.refresh_stress_reward_state(tid, force=True, user_id=target_user_id)
        try:
            deltas = self.stress_reward_system.compute_reaction_delta(
                reaction=str(reaction_type or "").strip().lower(),
                current_stress=target_state["stress"],
                current_reward=target_state["reward"],
            )
        except Exception as exc:
            logging.warning("stress/reward reaction delta failed: %s", exc)
            return False
        normalized_reaction = str(reaction_type or "").strip().lower()
        return self._persist_stress_reward_variations(
            target_user_id,
            tid,
            deltas,
            action=f"reaction:{normalized_reaction}",
        )

    def _apply_stress_reward_comment(self, post_id, text, tid):
        if not getattr(self, "stress_reward_enabled", False):
            return False
        try:
            target_user_id, _ = self.get_username_from_post(_pid(post_id))
            target_user_id = _pid(target_user_id)
        except Exception:
            return False
        if _no_id(target_user_id) or target_user_id == getattr(self, "user_id", None):
            return False
        annotation = self._annotate_stress_reward_text(
            "agent_comment_stress_reward_annotation",
            text,
            target_user_id=target_user_id,
        )
        tone = annotation.get("tone")
        if tone not in {"positive", "neutral", "critical", "hostile", "supportive"}:
            return False
        target_state = self.refresh_stress_reward_state(tid, force=True, user_id=target_user_id)
        try:
            deltas = self.stress_reward_system.compute_comment_delta(
                tone=tone,
                current_stress=target_state["stress"],
                current_reward=target_state["reward"],
                directness=annotation.get("directness", 1.0),
                support_strength=annotation.get("support_strength", 0.0),
            )
        except Exception as exc:
            logging.warning("stress/reward comment delta failed: %s", exc)
            return False
        return self._persist_stress_reward_variations(
            target_user_id,
            tid,
            deltas,
            action=f"comment:{tone}",
        )

    def _apply_stress_reward_share(self, post_id, text, tid):
        if not getattr(self, "stress_reward_enabled", False):
            return False
        try:
            target_user_id, _ = self.get_username_from_post(_pid(post_id))
            target_user_id = _pid(target_user_id)
        except Exception:
            return False
        if _no_id(target_user_id) or target_user_id == getattr(self, "user_id", None):
            return False
        annotation = self._annotate_stress_reward_text(
            "agent_post_stress_reward_annotation",
            text,
            target_user_id=target_user_id,
        )
        tone = annotation.get("tone")
        if tone == "supportive":
            tone = "positive"
        if tone not in {"positive", "hostile"}:
            return False
        target_state = self.refresh_stress_reward_state(tid, force=True, user_id=target_user_id)
        try:
            deltas = self.stress_reward_system.compute_share_delta(
                tone=tone,
                current_stress=target_state["stress"],
                current_reward=target_state["reward"],
                public_exposure=max(0.1, annotation.get("directness", 1.0)),
            )
        except Exception as exc:
            logging.warning("stress/reward share delta failed: %s", exc)
            return False
        return self._persist_stress_reward_variations(
            target_user_id,
            tid,
            deltas,
            action=f"share:{tone}",
        )

    def _get_user_opinions_map(self, user_id):
        if user_id is None:
            return {}
        response = self._post_json_api("get_user_opinions", {"user_id": _pid(user_id)})
        payload = self._decode_json_response(response, default={})
        if not isinstance(payload, dict):
            return {}

        parsed = {}
        for topic_name, raw_value in payload.items():
            opinion_value = raw_value
            if isinstance(raw_value, (list, tuple)) and raw_value:
                opinion_value = raw_value[0]
            elif isinstance(raw_value, dict):
                opinion_value = raw_value.get("opinion")
            try:
                parsed[str(topic_name)] = float(opinion_value)
            except (TypeError, ValueError):
                continue
        return parsed

    def _persist_user_opinions(self, opinions, *, tid, id_interacted_with=-1, id_post=-1):
        if not opinions:
            return False
        stubborn_topics = sorted(
            topic_name for topic_name in opinions.keys() if self._is_stubborn_topic(topic_name)
        )
        response = self._post_json_api(
            "set_user_opinions",
            {
                "user_id": _pid(self.user_id),
                "opinions": opinions,
                "round": _pid(tid),
                "id_interacted_with": _pid(
                    id_interacted_with if id_interacted_with is not None else -1
                ),
                "id_post": _pid(id_post if id_post is not None else -1),
                "stubborn_topics": stubborn_topics,
            },
        )
        payload = self._decode_json_response(response, default={})
        return str(payload.get("status")) == "200"

    def _get_post_topic_names(self, post_id):
        response = self._post_json_api("get_post_topics_name", {"post_id": _pid(post_id)})
        payload = self._decode_json_response(response, default=[])
        if not isinstance(payload, list):
            return []
        return [str(topic) for topic in payload if str(topic).strip()]

    def _build_current_opinion_payload(self, topic_names, fallback_value=None):
        if not topic_names:
            return {}
        self._ensure_opinion_map()
        payload = {}
        for topic_name in topic_names:
            current = self.opinions.get(topic_name) if isinstance(self.opinions, dict) else None
            if current is None:
                current = fallback_value
            if current is None:
                current = self._cold_start_opinion_value()
            if current is None:
                current = 0.5
            current = max(0.0, min(1.0, float(current)))
            if isinstance(self.opinions, dict):
                self.opinions[topic_name] = current
            payload[str(topic_name)] = current
        return payload

    def _seed_initial_opinions_if_needed(self):
        if not getattr(self, "opinions_enabled", False) or self.is_page:
            return
        self._ensure_opinion_map()
        if not self.opinions:
            return
        existing = self._get_user_opinions_map(self.user_id)
        if existing:
            self.opinions.update(existing)
            return
        seed_round = getattr(self, "joined_on", None)
        try:
            seed_round = int(seed_round)
        except (TypeError, ValueError):
            seed_round = 1
        if seed_round <= 0:
            seed_round = 1
        self._persist_user_opinions(self.opinions, tid=seed_round)

    def new_opinions(self, post_id, tid, text=""):
        if not getattr(self, "opinions_enabled", False) or self.is_page:
            return
        self._ensure_opinion_map()
        if not self.opinions:
            return
        topic_names = self._get_post_topic_names(post_id)
        if not topic_names:
            return
        author_id, _author_username = self.get_username_from_post(post_id)
        if author_id is None:
            legacy_author = self.get_user_from_post(post_id)
            try:
                author_id = _pid(legacy_author)
            except (TypeError, ValueError):
                author_id = None
        if author_id is None:
            return

        author_opinions = self._get_user_opinions_map(author_id)
        if not author_opinions:
            return
        params = dict((self.opinion_dynamics or {}).get("parameters") or {})
        method_name = str(
            (self.opinion_dynamics or {}).get("model_name") or "bounded_confidence"
        ).strip()
        update_fn = getattr(op_dynamics, method_name, op_dynamics.bounded_confidence)

        updated = {}
        for topic_name in topic_names:
            if self._is_stubborn_topic(topic_name):
                continue
            author_opinion = author_opinions.get(topic_name)
            if author_opinion is None:
                continue
            current = self.opinions.get(topic_name)
            new_value = update_fn(
                uid=self.user_id,
                x=current,
                y=float(author_opinion),
                text=text,
                topic=topic_name,
                group_classes=(self.opinion_dynamics or {}).get("opinion_groups"),
                base_url=self.base_url,
                llm_config=getattr(self, "llm_config", None),
                **params,
            )
            if new_value is None:
                new_value = current
            if new_value is None:
                new_value = self._cold_start_opinion_value()
            if new_value is None:
                new_value = 0.5
            new_value = max(0.0, min(1.0, float(new_value)))
            self.opinions[topic_name] = new_value
            updated[topic_name] = new_value

        self._persist_user_opinions(
            updated,
            tid=tid,
            id_interacted_with=author_id,
            id_post=post_id,
        )

    def _record_self_post_opinions(self, *, topic_ids=None, topic_names=None, tid):
        if not getattr(self, "opinions_enabled", False) or self.is_page:
            return
        topics = topic_names or topic_ids
        if not topics:
            return
        opinions = self._build_current_opinion_payload(topics)
        self._persist_user_opinions(
            opinions,
            tid=tid,
            id_interacted_with=self.user_id,
            id_post=-1,
        )

    def churn_system(self, tid):
        """
        Leave the system.

        :return:
        """
        st = json.dumps({"user_id": self.user_id, "left_on": tid})

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/churn"
        response = post(f"{api_url}", headers=headers, data=st)

        return response.__dict__["_content"].decode("utf-8")

    @staticmethod
    def _stress_likert_bucket(value):
        try:
            stress_value = max(0.0, min(1.0, float(value)))
        except Exception:
            stress_value = 0.0
        if stress_value <= 0.0:
            return 1, "none"
        if stress_value <= 0.25:
            return 2, "slightly stressed"
        if stress_value <= 0.5:
            return 3, "moderately stressed"
        if stress_value <= 0.75:
            return 4, "very stressed"
        return 5, "extremely stressed"

    def _stress_prompt_block(self, tid: int) -> str:
        if not getattr(self, "stress_reward_enabled", False):
            return ""
        try:
            state = self.refresh_stress_reward_state(tid, force=False)
        except Exception:
            return ""
        if not isinstance(state, dict):
            return ""
        level, label = self._stress_likert_bucket(state.get("stress", 0.0))
        return prompt_store.prompt(
            "base_agent__stress_prompt_block__1",
            label=label,
            level=level,
        )

    def _append_stress_level_to_prompt(self, *, base_prompt: str, tid: int):
        stress_block = self._stress_prompt_block(_pid(tid))
        if not stress_block:
            return base_prompt
        return f"{base_prompt}\n\n{stress_block}"

    def _append_system_messages_to_prompt(self, *, base_prompt: str, tid: int):
        messages = self._get_active_system_messages(tid)
        if not messages:
            return base_prompt

        rendered = ["Active system messages addressed to you for this round."]
        rendered.append(prompt_store.get("base_agent__append_system_messages_to_prompt__1"))
        for item in messages:
            rendered.append(f"- [{item['type']}] {item['message']}")
        return f"{base_prompt}\n\n" + "\n".join(rendered)

    def _get_active_system_messages(self, tid):
        response = self._post_json_api(
            "get_active_system_messages",
            {"user_id": _pid(self.user_id), "tid": _pid(tid)},
        )
        payload = self._decode_json_response(response, default=[])
        if not isinstance(payload, list):
            return []
        normalized = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            message_text = str(item.get("message") or "").strip()
            if not message_text:
                continue
            normalized.append(
                {
                    "type": str(item.get("type") or "system").strip() or "system",
                    "message": message_text,
                }
            )
        return normalized

    def reset_round_post_count(self):
        """Reset the post counter and restore base temperature after a round."""
        self.posts_this_round = 0
        self.replies_this_round = 0
        self.writing_actions_this_round = 0
        self._recent_comments_by_round_parent = {}
        self._recent_generated_comments = []
        self._proactive_affect_this_round = 0
        self.llm_config["temperature"] = self._base_temperature

    def _get_llm_config_for_write_action(self):
        """
        Return a fresh LLM config with per-round temperature ramping for writing actions.
        """
        fresh_config = self.__get_fresh_llm_config()
        temperature = min(
            self._base_temperature + (self.writing_actions_this_round * self._temperature_step),
            self._temperature_cap,
        )
        fresh_config["temperature"] = temperature
        return fresh_config

    def _record_writing_action(self):
        """Increment the per-round writing action counter."""
        self.writing_actions_this_round += 1

    def _consume_proactive_affect_budget(self) -> bool:
        """Consume one proactive-affect slot if under the round cap."""
        cap = int(getattr(self, "proactive_affect_cap_per_round", 2) or 2)
        used = int(getattr(self, "_proactive_affect_this_round", 0) or 0)
        if cap <= 0 or used >= cap:
            return False
        self._proactive_affect_this_round = used + 1
        return True

    @log_execution_time
    def select_action(self, tid, actions, max_length_thread_reading=10):
        """
        Post a message to the service.

        :param actions: The list of actions to select from.
        :param tid: The time id.
        :param max_length_thread_reading: The maximum length of the thread to read.
        """
        # Forum experiments do not allow repost/share of other users' content.
        if not federation.share_allowed():
            actions = [a for a in actions if str(a).upper() != "SHARE"]
        if not actions:
            actions = ["NONE"]

        np.random.shuffle(actions)
        acts = ",".join(actions)

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_base"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["handler_instructions_simple"]),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=self.__effify(self.prompts["handler_action"], actions=acts),
            silent=True,
            max_turns=1,
        )

        text = u1.chat_messages[u2][-1]["content"].replace("!", "").upper()
        u1.reset()
        u2.reset()

        if protocol_tokens.has_token(text, protocol_tokens.COMMENT):
            candidates = json.loads(self.read())
            if len(candidates) > 0:
                seed_post_id = _pid(random.sample(candidates, min(1, len(candidates)))[0])
                target = self._select_comment_target_via_thread_browse(seed_post_id, tid=tid)

                # If the agent decided not to comment after reading, still register an engagement vote.
                if target is None:
                    self.reaction(_pid(seed_post_id), check_follow=False, tid=tid)
                else:
                    target_post_id = _pid(target.get("post_id", seed_post_id))
                    comment_success = self.comment(
                        _pid(target_post_id),
                        max_length_threads=max_length_thread_reading,
                        tid=tid,
                        reply_to_username=target.get("username"),
                        reply_to_text=target.get("text"),
                        reply_target_depth=target.get("depth"),
                        reply_target_meta=target.get("quality_meta"),
                    )
                    if comment_success:
                        self.reaction(_pid(target_post_id), check_follow=False, tid=tid)
                    else:
                        self.reaction(_pid(seed_post_id), check_follow=False, tid=tid)

        elif protocol_tokens.has_token(text, protocol_tokens.POST):
            self.post(tid=tid)

        elif protocol_tokens.has_token(text, protocol_tokens.READ):
            candidates = json.loads(self.read())
            try:
                selected_post = random.sample(candidates, min(1, len(candidates)))
                selected_post_id = _pid(selected_post[0])
                self.reaction(selected_post_id, tid=tid)
                self.report(selected_post_id, tid=tid)
            except:
                pass

        # elif protocol_tokens.has_token(text, protocol_tokens.REPLY):
        #    selected_post = json.loads(self.read_mentions())
        #    if "status" not in selected_post:
        #        self.comment(
        #            _pid(selected_post[0]),
        #            max_length_threads=max_length_thread_reading,
        #            tid=tid,
        #        )

        elif protocol_tokens.has_token(text, protocol_tokens.SEARCH):
            candidates = json.loads(self.search())
            if "status" not in candidates and len(candidates) > 0:
                seed_post_id = _pid(random.sample(candidates, min(1, len(candidates)))[0])
                target = self._select_comment_target_via_thread_browse(seed_post_id, tid=tid)

                if target is None:
                    self.reaction(_pid(seed_post_id), check_follow=False, tid=tid)
                else:
                    target_post_id = _pid(target.get("post_id", seed_post_id))
                    comment_success = self.comment(
                        _pid(target_post_id),
                        max_length_threads=max_length_thread_reading,
                        tid=tid,
                        reply_to_username=target.get("username"),
                        reply_to_text=target.get("text"),
                        reply_target_depth=target.get("depth"),
                        reply_target_meta=target.get("quality_meta"),
                    )
                    if comment_success:
                        self.reaction(_pid(target_post_id), check_follow=False, tid=tid)
                    else:
                        self.reaction(_pid(seed_post_id), check_follow=False, tid=tid)

        elif protocol_tokens.has_token(text, protocol_tokens.FOLLOW):
            candidates = self.search_follow()
            if len(candidates) > 0:
                tot = sum([float(v) for v in candidates.values()])
                probs = [v / tot for v in candidates.values()]
                selected = np.random.choice(
                    [_pid(c) for c in candidates],
                    p=probs,
                    size=1,
                )[0]
                self.follow(tid=tid, target=selected, action="follow")

        # Forum keeps backward compatibility with older NEWS probabilities by treating
        # NEWS as a link-sharing alias.
        elif protocol_tokens.has_token(text, protocol_tokens.NEWS):
            article, website = self.select_link(tid=tid)
            if article and website and not isinstance(article, str):
                self.share_link(tid=tid, article=article, website=website)
            else:
                logging.info(
                    "Agent %s: No suitable article found for NEWS; skipping action.",
                    self.name,
                )

        elif protocol_tokens.has_token(text, protocol_tokens.SHARE_LINK):
            article, website = self.select_link(tid=tid)
            if article and website and not isinstance(article, str):
                self.share_link(tid=tid, article=article, website=website)
            else:
                logging.info(
                    "Agent %s: No suitable article found for SHARE_LINK; skipping action.",
                    self.name,
                )

        elif protocol_tokens.has_token(text, protocol_tokens.SHARE_IMAGE):
            image_post = self.select_standalone_image(tid=tid)
            if image_post:
                self.share_image(tid=tid, image_post=image_post)
            else:
                logging.info(
                    "Agent %s: No suitable image found for SHARE_IMAGE; skipping action.",
                    self.name,
                )

        elif protocol_tokens.has_token(text, protocol_tokens.SHARE):
            if not federation.share_allowed():
                logging.info(
                    "Agent %s: LLM selected SHARE, but share is disabled; skipping.",
                    self.name,
                )
            else:
                candidates = json.loads(self.read(article=True))
                if len(candidates) > 0:
                    selected_post = random.sample(candidates, 1)
                    self.share(_pid(selected_post[0]), tid=tid)

        elif protocol_tokens.has_token(text, protocol_tokens.CAST):
            candidates = json.loads(self.read())
            try:
                selected_post = random.sample(candidates, min(1, len(candidates)))
                self.cast(_pid(selected_post[0]), tid=tid)
            except:
                pass

        elif protocol_tokens.has_token(text, protocol_tokens.IMAGE):
            image, article_id = self.select_image(tid=tid)
            if image is not None:
                self.comment_image(image, tid=tid, article_id=article_id)

        return

    @log_execution_time
    def post(self, tid):
        """
        Post a message to the service.

        :param tid: the round id
        """

        # obtain the most recent (and frequent) interests of the agent
        interests, interests_id = self.__get_interests(tid)

        # Make sure we have valid interests to avoid template errors
        if not interests:
            interests = []
            interests_id = []
            print(f"Warning: No interests found for agent {self.name}. Using empty list.")

        # get recent sentiment on the selected interests
        api_url = f"{self.base_url}/get_sentiment"
        data = {"user_id": self.user_id, "interests": interests}
        response = post(
            f"{api_url}",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=json.dumps(data),
        )
        sentiment = json.loads(response.__dict__["_content"].decode("utf-8"))

        self.topics_opinions = prompt_store.get("base_agent__post__1")
        for s in sentiment:
            self.topics_opinions += f"{s['topic']}: {s['sentiment']} "
        if len(sentiment) == 0:
            self.topics_opinions = ""

        # Handle subsequent posts in the same round for topic variation
        is_subsequent_post = self.posts_this_round > 0

        style_context_text = ""
        style_context_meta = {
            "usage": "none",
            "root_count": 0,
            "distinct_author_count": 0,
            "mature": False,
        }

        # Add variation prompt for subsequent posts to ensure different content
        post_prompt = self.__effify(self.prompts["handler_post"], interests=interests)
        if is_subsequent_post:
            post_prompt = post_prompt + prompt_store.prompt(
                "base_agent__post__2",
                v1=self.posts_this_round + 1,
            )

        # Community style guidance can influence structure and tone, but not the topic.
        try:
            if getattr(self, "memory_enabled", False):
                style_context_text, style_context_meta = self._memory_build_post_style_context(
                    tid=_pid(tid)
                )
                if style_context_text:
                    post_prompt = style_context_text + "\n\n" + post_prompt
        except Exception:
            pass

        try:
            self._decision_log(
                {
                    "decision_type": "post_prompt_memory_usage",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "usage": style_context_meta.get("usage") or "none",
                    "root_count": int(style_context_meta.get("root_count") or 0),
                    "distinct_author_count": int(
                        style_context_meta.get("distinct_author_count") or 0
                    ),
                    "mature": bool(style_context_meta.get("mature")),
                }
            )
        except Exception:
            pass

        max_attempts = 3
        post_text = ""
        emotion_eval = ""
        post_structure_meta = {
            "valid_first_pass": True,
            "repair_used": False,
            "repair_valid": True,
            "reasons": [],
        }
        novelty_avoid_titles = []
        for attempt in range(1, max_attempts + 1):
            fresh_config = self._get_llm_config_for_write_action()
            if attempt > 1:
                fresh_config["temperature"] = min(
                    fresh_config["temperature"] + (0.2 * (attempt - 1)),
                    self._temperature_cap,
                )

            u1 = AssistantAgent(
                name=f"{self.name}",
                llm_config=fresh_config,
                system_message=self.__effify(self.prompts["agent_roleplay"], interests=interests),
                max_consecutive_auto_reply=1,
            )

            u2 = AssistantAgent(
                name=f"Handler",
                llm_config=fresh_config,
                system_message=self.prompts["handler_instructions"],
                max_consecutive_auto_reply=self._handler_auto_reply_turns(),
            )

            prompt = post_prompt
            if attempt > 1:
                prompt = post_prompt + prompt_store.get("base_agent__post__3")
            if attempt > 1 and novelty_avoid_titles:
                prompt += (
                    "\n\nNOVELTY NOTE: avoid recycling the recent topic family around "
                    + ", ".join(novelty_avoid_titles[:2])
                    + ". Pick a different angle or different interest."
                )

            prompt = self._append_system_messages_to_prompt(
                base_prompt=prompt,
                tid=_pid(tid),
            )
            prompt = self._append_stress_level_to_prompt(base_prompt=prompt, tid=_pid(tid))

            u2.initiate_chat(
                u1,
                message=prompt,
                silent=True,
                max_turns=1,
            )

            post_text = self._extract_generated_chat_content(
                u2, u1, prompt_hint=prompt, skip_emotion_like=True
            )
            post_text = self.__clean_text(post_text)
            if not self._is_generated_text_usable(post_text):
                return None
            # Avoid markdown emphasis causing bold rendering in the UI.
            post_text = post_text.replace("*", "")
            post_text, length_meta = self._enforce_text_limits(
                text=post_text,
                mode="post",
                context_text=post_prompt,
                interests=interests,
            )
            try:
                self._decision_log(
                    {
                        "decision_type": "length_enforcement",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "mode": "post",
                        **length_meta,
                    }
                )
            except Exception:
                pass

            if len(post_text) < 3:
                continue

            emotion_eval = self._extract_optional_emotion_eval(u2, u1)

            if getattr(self, "forum_post_structure_strict", False):
                validation = self._validate_structured_post_text(post_text)
                post_structure_meta = {
                    "valid_first_pass": bool(validation.get("valid")),
                    "repair_used": False,
                    "repair_valid": bool(validation.get("valid")),
                    "reasons": list(validation.get("reasons") or []),
                }
                if not validation.get("valid"):
                    repaired = self._repair_structured_post_text(
                        post_text,
                        interests=interests,
                    )
                    repaired = repaired.replace("*", "")
                    repaired, _ = self._enforce_text_limits(
                        text=repaired,
                        mode="post",
                        context_text=post_prompt,
                        interests=interests,
                    )
                    repaired_validation = self._validate_structured_post_text(repaired)
                    post_structure_meta["repair_used"] = True
                    post_structure_meta["repair_valid"] = bool(repaired_validation.get("valid"))
                    post_structure_meta["reasons"] = list(
                        repaired_validation.get("reasons") or validation.get("reasons") or []
                    )
                    if repaired_validation.get("valid"):
                        post_text = repaired
                    else:
                        post_text = ""

                try:
                    self._decision_log(
                        {
                            "decision_type": "post_structure_validation",
                            "run_id": getattr(self, "memory_run_id", None),
                            "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                            "agent_name": getattr(self, "name", None),
                            "tid": _pid(tid),
                            "attempt": int(attempt),
                            "post_structure_valid_first_pass": bool(
                                post_structure_meta.get("valid_first_pass")
                            ),
                            "post_structure_repair_used": bool(
                                post_structure_meta.get("repair_used")
                            ),
                            "post_structure_repair_valid": bool(
                                post_structure_meta.get("repair_valid")
                            ),
                            "reasons": list(post_structure_meta.get("reasons") or []),
                        }
                    )
                except Exception:
                    pass

                if len(post_text) < 3:
                    continue

                fingerprint, topic_matches = self._post_find_recent_topic_matches(
                    text_value=post_text,
                    tid=_pid(tid),
                )
                is_stale_topic = bool(topic_matches)
                try:
                    self._decision_log(
                        {
                            "decision_type": "post_topic_freshness",
                            "run_id": getattr(self, "memory_run_id", None),
                            "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                            "agent_name": getattr(self, "name", None),
                            "tid": _pid(tid),
                            "attempt": int(attempt),
                            "stale_topic": bool(is_stale_topic),
                            "topic_title": fingerprint.get("title") or "",
                            "topic_entities": fingerprint.get("entities") or [],
                            "recent_matches": topic_matches,
                        }
                    )
                except Exception:
                    pass
            if is_stale_topic:
                novelty_avoid_titles = [
                    match.get("title")
                    for match in topic_matches
                    if isinstance(match, dict) and str(match.get("title") or "").strip()
                ][:2]
                post_text = ""
                continue

            if not self._is_recent_duplicate(post_text):
                break
            logging.info(
                f"[{self.name}] Duplicate post detected (attempt {attempt}/{max_attempts}), regenerating..."
            )

        # avoid posting empty messages
        if len(post_text) < 3:
            return

        hashtags = self.__extract_components(post_text, c_type="hashtags")
        mentions = self.__extract_components(post_text, c_type="mentions")

        st = json.dumps(
            {
                "user_id": self.user_id,
                "tweet": post_text.replace('"', ""),
                "emotions": emotion_eval,
                "hashtags": hashtags,
                "mentions": mentions,
                "tid": tid,
                "topics": interests_id,
                **federation.post_fields(
                    self.user_id, post_text, self._crosspost_adapt, self._crosspost_decider(), tid
                ),
            }
        )

        u1.reset()
        u2.reset()

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/post"
        post(f"{api_url}", headers=headers, data=st)
        self.__record_post(post_text)

        # Run-scoped memory: record that we authored a post and refresh community digest periodically.
        try:
            self._memory_after_post(tid=_pid(tid), post_text=post_text, topics=interests)
        except Exception:
            pass

        if getattr(self, "opinions_enabled", False) and interests:
            try:
                self._record_self_post_opinions(topic_names=interests, tid=_pid(tid))
            except Exception:
                pass

        # update topic of interest with the ones used to generate the post
        api_url = f"{self.base_url}/set_user_interests"
        data = {"user_id": self.user_id, "interests": interests, "round": tid}
        post(f"{api_url}", headers=headers, data=json.dumps(data))

        # Increment post counter for this round
        self.posts_this_round += 1
        self._record_writing_action()

    @log_execution_time
    def comment(
        self,
        post_id: int,
        tid,
        max_length_threads=None,
        reply_to_username=None,
        reply_to_text=None,
        reply_target_depth=None,
        reply_target_meta=None,
    ):
        """
        Generate a comment to an existing post

        :param post_id: the post id
        :param tid: the round id
        :param max_length_threads: the maximum length of the thread to read for context
        :param reply_to_username: optional explicit author of the last message (for accurate targeting)
        :param reply_to_text: optional explicit last message text (for accurate targeting)
        :param reply_target_depth: optional structured depth of the reply target
        :param reply_target_meta: optional quality metadata from thread browsing
        """

        conversation = self.__get_thread(post_id, max_tweets=max_length_threads)
        conv = "".join(conversation)

        # Ensure the intended reply target is the LAST line in the prompt, even if the thread is long.
        if reply_to_username and reply_to_text:
            try:
                uname = str(reply_to_username).strip().lstrip("@")
            except Exception:
                uname = None
            try:
                txt = str(reply_to_text).strip()
            except Exception:
                txt = ""

            if uname and txt:
                conv = conv.rstrip() + "\n" + f"@{uname} - {txt}\n"

        # Keep the last part of the thread to reduce context length for Ollama while preserving
        # the immediate reply target and nearby context.
        max_chars = (
            getattr(self, "max_thread_context_chars", DEFAULT_MAX_THREAD_CONTEXT_CHARS)
            or DEFAULT_MAX_THREAD_CONTEXT_CHARS
        )
        if max_chars > 0 and len(conv) > max_chars:
            conv = conv[-max_chars:]

        conv_raw = conv

        # Get the author of the post being replied to
        if reply_to_username:
            parent_author = str(reply_to_username).strip().lstrip("@")
        else:
            parent_author = self.get_user_from_post(post_id)
        self.replying_to = parent_author  # Store for use in __effify

        # Memory context (run-scoped): social + thread + community digest.
        other_user_id, other_username = (None, None)
        try:
            other_user_id, other_username = self._memory_get_author_id_and_username(_pid(post_id))
        except Exception:
            other_user_id, other_username = (None, None)

        thread_root_id = None
        try:
            thread_root_id = self._memory_get_thread_root_id(_pid(post_id))
        except Exception:
            thread_root_id = None
        if thread_root_id is None:
            thread_root_id = _pid(post_id)
        target_quality = (
            dict(reply_target_meta)
            if isinstance(reply_target_meta, dict)
            else self._resolve_forum_reply_target_meta(
                post_id=_pid(post_id),
                thread_root_id=_pid(thread_root_id),
                reply_depth=reply_target_depth,
                reply_to_text=reply_to_text or "",
            )
        )
        reply_depth = int(
            target_quality.get(
                "reply_depth",
                (
                    reply_target_depth
                    if reply_target_depth is not None
                    else (0 if _pid(post_id) == _pid(thread_root_id) else 1)
                ),
            )
            or 0
        )
        subtle_memory_mode = self._memory_use_subtle_prompt_mode()

        memory_text = ""
        memory_meta = {}
        memory_cues = {}
        memory_cues_block = ""
        memory_plan_hint = ""
        high_affect_signal = {
            "is_high_affect": False,
            "confidence": 0.0,
            "source": "rules",
            "triggers": {},
        }
        high_affect_flags = ""
        recalled_pack = {
            "items": [],
            "counts_by_bucket": {},
            "has_usable_memories": False,
            "prompt_block": "",
        }
        recalled_memories_block = ""
        memory_usage_requirement = ""

        try:
            if getattr(self, "memory_enabled", False):
                query_text = self._memory_build_query_text(
                    "compose a reply in this thread",
                    conv_raw,
                    reply_to_text or "",
                    f"reply_to={other_username or parent_author or ''}",
                )
                if subtle_memory_mode:
                    mem_text, memory_meta = self._memory_build_reply_context(
                        query_text=query_text,
                        other_user_id=other_user_id,
                        thread_root_id=thread_root_id,
                        other_username=other_username or parent_author,
                        round_id=tid,
                    )
                else:
                    mem_text, memory_meta = self._memory_build_tiered_context(
                        query_text=query_text,
                        other_user_id=other_user_id,
                        thread_root_id=thread_root_id,
                        other_username=other_username or parent_author,
                        round_id=tid,
                        uncertainty_score=0.55,
                    )
                if mem_text:
                    memory_text = mem_text
                    if not subtle_memory_mode:
                        conv = mem_text + "\n\n" + conv
        except Exception:
            pass

        # obtain the most recent (and frequent) interests of the agent
        # interests, _ = self.__get_interests(tid)

        # get the post_id topics
        api_url = f"{self.base_url}/get_post_topics_name"
        response = get(
            f"{api_url}",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=json.dumps({"post_id": post_id}),
        )
        interests = json.loads(response.__dict__["_content"].decode("utf-8"))

        # get the opinion on the topics (if present)
        self.topics_opinions = ""
        if len(interests) > 0:
            # get recent sentiment on the selected interests
            api_url = f"{self.base_url}/get_sentiment"
            data = {"user_id": self.user_id, "interests": interests}
            response = post(
                f"{api_url}",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=json.dumps(data),
            )
            sentiment = json.loads(response.__dict__["_content"].decode("utf-8"))

            self.topics_opinions = prompt_store.get("base_agent__comment__1")
            for s in sentiment:
                self.topics_opinions += f"{s['topic']}: {s['sentiment']} "
            if len(sentiment) == 0:
                self.topics_opinions = ""

        try:
            if getattr(self, "memory_nuance_enabled", True):
                memory_cues = self._memory_build_conversation_cues(
                    memory_text=memory_text,
                    memory_meta=memory_meta,
                    target_username=other_username or parent_author,
                    mode="comment",
                )
                memory_cues_block = self._memory_format_conversation_cues(memory_cues)
                scope = memory_cues.get("scope") if isinstance(memory_cues, dict) else "none"
                if (
                    memory_cues_block
                    and scope in {"strong", "partial", "degraded"}
                    and getattr(self, "memory_nuance_planner_enabled", True)
                    and not subtle_memory_mode
                ):
                    memory_plan_hint = self._memory_plan_reply_strategy(
                        mode="comment",
                        mention_author=other_username or parent_author or "",
                        mention_text=reply_to_text or "",
                        thread_context=conv_raw,
                        memory_cues_block=memory_cues_block,
                        interests=interests,
                    )
        except Exception:
            memory_cues = {}
            memory_cues_block = ""
            memory_plan_hint = ""

        try:
            self._decision_log(
                {
                    "decision_type": "reply_memory_mode",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "mode": "comment",
                    "memory_prompt_mode": "subtle_forum" if subtle_memory_mode else "legacy",
                    "cross_thread_callback_used": bool(
                        memory_meta.get("cross_thread_callback_candidate")
                    ),
                    "continuity_text": self._decision_compact_text(
                        memory_meta.get("continuity_text"), 320
                    ),
                }
            )
        except Exception:
            pass

        incoming_text_for_signal = str(reply_to_text or "").strip()
        incoming_author_for_signal = str(reply_to_username or "").strip().lstrip("@")
        if not incoming_text_for_signal:
            incoming_text_for_signal, incoming_author_for_signal = (
                self._extract_last_thread_message(conv_raw)
            )
        if not incoming_author_for_signal:
            incoming_author_for_signal = (
                str(other_username or parent_author or "").strip().lstrip("@")
            )

        try:
            if getattr(self, "memory_high_affect_enabled", True) and not subtle_memory_mode:
                high_affect_signal = self._detect_high_affect_signal(
                    incoming_text=incoming_text_for_signal,
                    thread_context=conv_raw,
                    other_user_id=other_user_id,
                    thread_root_id=thread_root_id,
                    round_id=tid,
                    target_username=incoming_author_for_signal,
                )
                high_affect_flags = self._memory_format_high_affect_flags(high_affect_signal)

                if bool(high_affect_signal.get("is_high_affect")):
                    recalled_pack = self._memory_collect_high_affect_recall(
                        incoming_text=incoming_text_for_signal,
                        thread_context=conv_raw,
                        other_user_id=other_user_id,
                        thread_root_id=thread_root_id,
                        round_id=tid,
                        target_username=incoming_author_for_signal,
                    )
                    recalled_memories_block = str(recalled_pack.get("prompt_block") or "").strip()
                    if recalled_memories_block:
                        requirement_template = (
                            self.prompts.get("memory_callback_requirements_comment")
                            if isinstance(self.prompts, dict)
                            else ""
                        )
                        if isinstance(requirement_template, str) and requirement_template.strip():
                            try:
                                memory_usage_requirement = requirement_template.format(
                                    high_affect_flags=high_affect_flags,
                                    recalled_memories_block=recalled_memories_block,
                                    incoming_text=incoming_text_for_signal,
                                    incoming_author=incoming_author_for_signal,
                                ).strip()
                            except Exception:
                                memory_usage_requirement = requirement_template.strip()
                        else:
                            memory_usage_requirement = prompt_store.get("base_agent__comment__2")
                        triggers = high_affect_signal.get("triggers")
                        if isinstance(triggers, dict) and triggers.get("incoming_anecdote"):
                            memory_usage_requirement += (
                                " Since the incoming message used a personal story, "
                                "mirror with one short relevant memory if available."
                            )
        except Exception:
            high_affect_signal = {
                "is_high_affect": False,
                "confidence": 0.0,
                "source": "rules",
                "triggers": {},
            }
            high_affect_flags = ""
            recalled_pack = {
                "items": [],
                "counts_by_bucket": {},
                "has_usable_memories": False,
                "prompt_block": "",
            }
            recalled_memories_block = ""
            memory_usage_requirement = ""

        try:
            self._decision_log(
                {
                    "decision_type": "high_affect_detection",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "target_username": incoming_author_for_signal,
                    "incoming_text": self._decision_compact_text(incoming_text_for_signal, 280),
                    "high_affect_signal": high_affect_signal,
                }
            )
            if bool(high_affect_signal.get("is_high_affect")):
                self._decision_log(
                    {
                        "decision_type": "high_affect_recall",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "post_id": _pid(post_id),
                        "counts_by_bucket": recalled_pack.get("counts_by_bucket"),
                        "has_usable_memories": bool(recalled_pack.get("has_usable_memories")),
                        "recalled_memories_block": self._decision_compact_text(
                            recalled_memories_block, 800
                        ),
                    }
                )
        except Exception:
            pass

        # Proactive affect detection (personality-driven, complements reactive)
        proactive_signal = {
            "is_proactive_high_affect": False,
            "mode": None,
            "confidence": 0.0,
            "reasons": [],
            "dominant_view_detected": False,
        }
        proactive_affect_block = ""
        proactive_triggered = False
        try:
            if getattr(self, "proactive_affect_enabled", True):
                proactive_signal = self._detect_proactive_high_affect_signal(
                    thread_context=conv_raw,
                    round_id=tid,
                )
                if proactive_signal.get("is_proactive_high_affect"):
                    proactive_affect_block = self._format_proactive_affect_block(proactive_signal)
                    proactive_triggered = True
        except Exception:
            pass

        effective_affect_signal = self._build_effective_affect_signal(
            high_affect_signal, proactive_signal
        )

        try:
            if proactive_signal.get("is_proactive_high_affect"):
                self._decision_log(
                    {
                        "decision_type": "proactive_affect_detection",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "post_id": _pid(post_id),
                        "proactive_signal": proactive_signal,
                        "general_opinion_fallback_used": bool(
                            recalled_pack.get("general_opinion_fallback_used")
                            or memory_meta.get("general_opinion_fallback_used")
                        ),
                    }
                )
        except Exception:
            pass

        style_catalog = self._build_comment_style_options(
            reply_depth=reply_depth,
            effective_affect_signal=effective_affect_signal,
        )
        forced_skip_reason = self._forum_forced_skip_reason(target_quality)
        if forced_skip_reason:
            style_selection = {
                "selected_style": "SKIP",
                "available_styles": style_catalog.get("style_names") or [],
                "quick_styles_allowed": bool(style_catalog.get("quick_styles_allowed")),
                "forced_skip_reason": forced_skip_reason,
            }
        else:
            style_selection = self._select_comment_style(
                conv,
                interests,
                reply_depth=reply_depth,
                target_quality=target_quality,
                return_metadata=True,
                memory_cues_block=memory_cues_block,
                memory_scope=(
                    memory_cues.get("scope") if isinstance(memory_cues, dict) else "none"
                ),
                memory_callback_hint=(
                    memory_cues.get("callback_hint") if isinstance(memory_cues, dict) else ""
                ),
                memory_argument_hint=(
                    memory_cues.get("argument_hint") if isinstance(memory_cues, dict) else ""
                ),
                memory_tone_hint=(
                    memory_cues.get("tone_hint") if isinstance(memory_cues, dict) else ""
                ),
                high_affect_flags=high_affect_flags,
                recalled_memories_block=recalled_memories_block,
                memory_usage_requirement=memory_usage_requirement,
                effective_affect_signal=effective_affect_signal,
                proactive_affect_block=proactive_affect_block,
            )
        comment_style = style_selection.get("selected_style") or "SKIP"
        self._log_comment_style_selection(
            tid=tid,
            post_id=_pid(post_id),
            thread_root_id=_pid(thread_root_id),
            reply_depth=reply_depth,
            target_quality=target_quality,
            style_selection=style_selection,
        )

        # Style skip: LLM decided there's nothing substantive to add
        if comment_style == "SKIP":
            logging.info(
                "[%s] Style selector chose SKIP — declining to comment on post %s",
                self.name,
                post_id,
            )
            return False

        # Step 2: Get style-specific prompt (fallback to handler_comment if not found)
        style_prompt_key = f"handler_comment_{comment_style}"
        if style_prompt_key not in self.prompts:
            style_prompt_key = "handler_comment"

        fresh_config = self._get_llm_config_for_write_action()

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=fresh_config,
            system_message=self.__effify(
                self.prompts["agent_roleplay_comments_share"], interests=interests
            ),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=fresh_config,
            system_message=self.__effify(self.prompts["handler_instructions"]),
            max_consecutive_auto_reply=self._handler_auto_reply_turns(),
        )

        conv_for_prompt = conv
        if proactive_affect_block:
            conv_for_prompt = proactive_affect_block + "\n\n" + conv_for_prompt
        if high_affect_flags and not subtle_memory_mode:
            conv_for_prompt = high_affect_flags + "\n\n" + conv_for_prompt
        if recalled_memories_block and not subtle_memory_mode:
            conv_for_prompt = recalled_memories_block + "\n\n" + conv_for_prompt
        if memory_usage_requirement and not subtle_memory_mode:
            conv_for_prompt = memory_usage_requirement + "\n\n" + conv_for_prompt
        if memory_cues_block and not subtle_memory_mode:
            conv_for_prompt = memory_cues_block + "\n\n" + conv_for_prompt
        if memory_plan_hint and not subtle_memory_mode:
            conv_for_prompt = memory_plan_hint + "\n\n" + conv_for_prompt

        comment_prompt = self.__effify(
            self.prompts[style_prompt_key],
            conv=conv_for_prompt,
            memory_cues_block=memory_cues_block,
            memory_scope=(memory_cues.get("scope") if isinstance(memory_cues, dict) else "none"),
            memory_callback_hint=(
                memory_cues.get("callback_hint") if isinstance(memory_cues, dict) else ""
            ),
            memory_argument_hint=(
                memory_cues.get("argument_hint") if isinstance(memory_cues, dict) else ""
            ),
            memory_tone_hint=(
                memory_cues.get("tone_hint") if isinstance(memory_cues, dict) else ""
            ),
            memory_plan_hint=memory_plan_hint,
            high_affect_flags=high_affect_flags,
            recalled_memories_block=recalled_memories_block,
            proactive_affect_block=proactive_affect_block,
            memory_usage_requirement=memory_usage_requirement,
        )
        comment_prompt = self._append_system_messages_to_prompt(
            base_prompt=comment_prompt,
            tid=_pid(tid),
        )
        comment_prompt = self._append_stress_level_to_prompt(
            base_prompt=comment_prompt,
            tid=_pid(tid),
        )
        u2.initiate_chat(
            u1,
            message=comment_prompt,
            silent=True,
            max_turns=1,
        )

        post_text = self._extract_generated_chat_content(
            u2, u1, prompt_hint=comment_prompt, skip_emotion_like=True
        )

        # cleaning the post text of some unwanted characters
        post_text = self.__clean_text(post_text)
        if not self._is_generated_text_usable(post_text):
            return False
        original_post_text = post_text

        memory_required = bool(
            (not subtle_memory_mode)
            and bool(high_affect_signal.get("is_high_affect"))
            and bool(recalled_pack.get("has_usable_memories"))
            and bool(recalled_pack.get("items"))
        )
        callback_ok, callback_reason = self._memory_reply_references_recalled_item(
            post_text,
            recalled_pack.get("items"),
        )
        callback_retry_used = False
        callback_retry_ok = callback_ok

        max_retries = int(getattr(self, "memory_high_affect_callback_retry_count", 1) or 0)
        if subtle_memory_mode:
            max_retries = 0
        if memory_required and not callback_ok and max_retries > 0:
            callback_retry_used = True
            rewritten = self._memory_rewrite_reply_with_callback(
                draft_text=post_text,
                thread_context=conv_for_prompt,
                recalled_memories_block=recalled_memories_block,
                memory_usage_requirement=memory_usage_requirement,
                high_affect_flags=high_affect_flags,
                interests=interests,
            )
            if isinstance(rewritten, str) and rewritten.strip():
                post_text = rewritten.strip()
            callback_retry_ok, callback_reason = self._memory_reply_references_recalled_item(
                post_text,
                recalled_pack.get("items"),
            )
            if not self._is_generated_text_usable(post_text):
                post_text = original_post_text
                callback_retry_ok, callback_reason = self._memory_reply_references_recalled_item(
                    post_text,
                    recalled_pack.get("items"),
                )

        try:
            self._decision_log(
                {
                    "decision_type": "memory_callback_check",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "memory_required": bool(memory_required),
                    "callback_ok_first_pass": bool(callback_ok),
                    "callback_retry_used": bool(callback_retry_used),
                    "callback_ok_final": bool(callback_retry_ok),
                    "callback_reason": callback_reason,
                }
            )
        except Exception:
            pass

        post_text, length_meta = self._enforce_text_limits(
            text=post_text,
            mode="comment",
            context_text=conv_for_prompt,
            interests=interests,
        )
        try:
            self._decision_log(
                {
                    "decision_type": "length_enforcement",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    **length_meta,
                }
            )
        except Exception:
            pass

        # avoid posting empty messages or SKIP signals from the LLM
        if len(post_text) < 3 or post_text.strip().upper() == "SKIP":
            return False

        emotion_eval = self._extract_optional_emotion_eval(u2, u1)

        payload_text = (
            post_text.replace('"', "")
            .replace(f"{self.name}", "")
            .replace(":", "")
            .replace("*", "")
            .strip()
        )
        if not self._is_generated_text_usable(payload_text):
            payload_text = original_post_text
            payload_text = (
                payload_text.replace('"', "")
                .replace(f"{self.name}", "")
                .replace(":", "")
                .replace("*", "")
                .strip()
            )
        if len(payload_text) < 3:
            return False

        hashtags = self.__extract_components(payload_text, c_type="hashtags")
        mentions = self.__extract_components(payload_text, c_type="mentions")

        # Policy: within the same round and same parent, allow only if text differs.
        if self._has_recent_identical_comment(tid=tid, parent_post_id=post_id, text=payload_text):
            logging.info(
                "[%s] Skipping identical same-round reply on parent %s",
                self.name,
                post_id,
            )
            return False

        # Thread-level dedup: check if a near-duplicate already exists in the thread.
        try:
            if self._is_thread_duplicate(payload_text, conversation):
                logging.info(
                    "[%s] Skipping thread-duplicate comment on post %s",
                    self.name,
                    post_id,
                )
                return False
        except Exception:
            pass
        self._record_generated_comment(payload_text)

        client_action_id = self._build_comment_client_action_id(
            tid=tid,
            parent_post_id=post_id,
            text=payload_text,
        )

        # Ensure the parent author is notified even if the reply text doesn't include an @ mention.
        try:
            if isinstance(parent_author, str) and parent_author and parent_author != self.name:
                mention_token = f"@{parent_author.lstrip('@')}"
                if mention_token not in mentions:
                    mentions.append(mention_token)
        except Exception:
            pass

        st = json.dumps(
            {
                "user_id": self.user_id,
                "post_id": post_id,
                "text": payload_text,
                "emotions": emotion_eval,
                "hashtags": hashtags,
                "mentions": mentions,
                "tid": tid,
                "client_action_id": client_action_id,
            }
        )

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        api_url = f"{self.base_url}/comment"
        response = post(f"{api_url}", headers=headers, data=st)
        if int(getattr(response, "status_code", 0) or 0) != 200:
            return False

        try:
            self._apply_stress_reward_comment(post_id=post_id, text=payload_text, tid=tid)
        except Exception as exc:
            logging.warning("stress/reward comment application failed: %s", exc)

        deduped = False
        try:
            parsed = json.loads(response.__dict__["_content"].decode("utf-8"))
            deduped = bool(parsed.get("deduped", False))
        except Exception:
            deduped = False

        self._record_recent_comment(tid=tid, parent_post_id=post_id, text=payload_text)

        if not deduped:
            self._record_writing_action()
            if proactive_triggered:
                self._consume_proactive_affect_budget()

        # Run-scoped memory: record interaction + update social/thread cards.
        try:
            target_text = reply_to_text
            if target_text is None:
                try:
                    target_text = self.__get_post(post_id)
                except Exception:
                    target_text = ""
            if other_user_id is not None and thread_root_id is not None:
                self._memory_after_comment(
                    tid=_pid(tid),
                    target_post_id=_pid(post_id),
                    thread_root_id=_pid(thread_root_id),
                    other_user_id=_pid(other_user_id),
                    other_username=str(other_username or parent_author or "").strip().lstrip("@"),
                    other_text=str(target_text or "").strip(),
                    my_text=str(post_text or "").strip(),
                    conv_text=str(conv_raw or ""),
                )
        except Exception:
            pass

        res = self.__evaluate_follow(post_text, post_id, "follow", tid)

        # update topic of interest with the ones from the post
        # get the root post id
        api_url = f"{self.base_url}/get_thread_root"
        response = get(f"{api_url}", headers=headers, data=json.dumps({"post_id": post_id}))
        data = json.loads(response.__dict__["_content"].decode("utf-8"))
        self.__update_user_interests(data, tid)

        # if not followed, test unfollow
        if res is None:
            self.__evaluate_follow(post_text, post_id, "unfollow", tid)

        if getattr(self, "opinions_enabled", False):
            try:
                self.new_opinions(post_id, tid, post_text)
            except Exception:
                pass

        return True

    @log_execution_time
    def reply(self, tid: int, max_length_thread_reading: int = 10):
        """
        Handle a mention notification (reply vs upvote/downvote/ignore) with guardrails to prevent
        infinite A-B-A loops.

        :param tid: current round/time id
        :param max_length_thread_reading: maximum depth of thread context to read
        """
        selected_post = json.loads(self.read_mentions())

        post_id = None
        if isinstance(selected_post, dict):
            if selected_post.get("status") == 404:
                return
            post_id = selected_post.get("post_id")
        elif isinstance(selected_post, list):
            if not selected_post:
                return
            post_id = selected_post[0]
        else:
            return

        if post_id is None:
            return

        try:
            post_id = _pid(post_id)
        except (TypeError, ValueError):
            return

        # Fetch mention/comment details for decision + accurate reply targeting.
        mention_text = None
        try:
            mention_text = self.__get_post(post_id)
        except Exception:
            mention_text = None

        mention_user_id, mention_username = (None, None)
        try:
            mention_user_id, mention_username = self.get_username_from_post(post_id)
        except Exception:
            mention_user_id, mention_username = (None, None)

        if not mention_username:
            try:
                mention_username = self.get_user_from_post(post_id)
            except Exception:
                mention_username = None

        # Thread root id for depth guardrail (fallback to post_id).
        thread_root_id = None
        try:
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            api_url = f"{self.base_url}/get_thread_root"
            response = get(
                f"{api_url}",
                headers=headers,
                data=json.dumps({"post_id": _pid(post_id)}),
            )
            thread_root_id = json.loads(response.__dict__["_content"].decode("utf-8"))
            thread_root_id = _pid(thread_root_id)
        except Exception:
            thread_root_id = _pid(post_id)

        other_user_key = mention_user_id if mention_user_id is not None else mention_username
        subtle_memory_mode = self._memory_use_subtle_prompt_mode()

        # Hard guardrails for replying (votes/ignore still allowed).
        budget_ok = self.replies_this_round < self.max_replies_per_round

        cooldown_ok = True
        if other_user_key is not None:
            last_reply_round = self.last_replied_to.get(other_user_key, -999)
            cooldown_ok = (tid - last_reply_round) >= self.reply_cooldown_rounds

        depth_ok = True
        if other_user_key is not None and thread_root_id is not None:
            depth_key = (_pid(thread_root_id), other_user_key)
            depth_ok = self.reply_chain_depths.get(depth_key, 0) < int(self.max_reply_chain_depth)

        # Absolute depth limit and thread comment cap: both require the thread tree.
        abs_depth_ok = True
        thread_cap_ok = True
        tree_data = None
        max_abs_depth = int(getattr(self, "max_absolute_reply_depth", 0) or 0)
        max_comments = int(getattr(self, "max_comments_per_thread", 0) or 0)
        if (max_abs_depth > 0 or max_comments > 0) and thread_root_id is not None:
            try:
                tree_data = self.__get_thread_tree(_pid(thread_root_id), limit=200)
            except Exception:
                tree_data = None

            if isinstance(tree_data, dict) and tree_data.get("posts"):
                posts_list = tree_data["posts"]

                # Thread comment cap
                if max_comments > 0 and len(posts_list) >= max_comments:
                    thread_cap_ok = False

                # Absolute depth computation
                if max_abs_depth > 0:
                    try:
                        parent_map = {}
                        for p in posts_list:
                            try:
                                pid = _pid(p.get("post_id"))
                                ct = p.get("comment_to")
                                parent_map[pid] = (
                                    ct
                                    if ct is not None and ct not in ("-1", -1, 0, "0", "")
                                    else None
                                )
                            except Exception:
                                pass
                        current = _pid(post_id)
                        post_depth = 0
                        visited = set()
                        while (
                            current in parent_map
                            and parent_map[current] is not None
                            and current not in visited
                        ):
                            visited.add(current)
                            current = parent_map[current]
                            post_depth += 1
                        if post_depth >= max_abs_depth:
                            abs_depth_ok = False
                    except Exception:
                        pass

        reply_allowed = budget_ok and cooldown_ok and depth_ok and abs_depth_ok and thread_cap_ok

        reply_block_reasons = []
        if not budget_ok:
            reply_block_reasons.append("per-round reply budget reached")
        if not cooldown_ok:
            reply_block_reasons.append("cooldown active for this user")
        if not depth_ok:
            reply_block_reasons.append(prompt_store.get("base_agent__reply__1"))
        if not abs_depth_ok:
            reply_block_reasons.append("absolute reply depth limit reached")
        if not thread_cap_ok:
            reply_block_reasons.append("thread comment cap reached")

        # Build a compact thread context for the decision model.
        try:
            thread_lines = self.__get_thread(post_id, max_tweets=max_length_thread_reading)
        except Exception:
            thread_lines = []

        if mention_username and mention_text:
            thread_lines = list(thread_lines)
            thread_lines.append(f"@{mention_username} - {str(mention_text).strip()}\n")

        thread_context = "".join(thread_lines)
        max_chars = (
            getattr(self, "max_thread_context_chars", DEFAULT_MAX_THREAD_CONTEXT_CHARS)
            or DEFAULT_MAX_THREAD_CONTEXT_CHARS
        )
        if max_chars > 0 and len(thread_context) > max_chars:
            thread_context = thread_context[-max_chars:]

        # Memory context can influence whether we reply vs upvote/downvote/ignore.
        memory_injected = False
        memory_preview = ""
        memory_meta = {}
        memory_cues = {}
        memory_cues_block = ""
        try:
            if getattr(self, "memory_enabled", False):
                query_text = self._memory_build_query_text(
                    "decide mention action",
                    mention_text or "",
                    thread_context,
                    f"mention_author={mention_username or ''}",
                )
                if subtle_memory_mode:
                    mem_text, memory_meta = self._memory_build_reply_context(
                        query_text=query_text,
                        other_user_id=mention_user_id,
                        thread_root_id=thread_root_id,
                        other_username=mention_username,
                        round_id=tid,
                    )
                else:
                    mem_text, memory_meta = self._memory_build_tiered_context(
                        query_text=query_text,
                        other_user_id=mention_user_id,
                        thread_root_id=thread_root_id,
                        other_username=mention_username,
                        round_id=tid,
                        uncertainty_score=0.75,
                    )
                if mem_text:
                    memory_injected = True
                    memory_preview = mem_text
                    if not subtle_memory_mode:
                        thread_context = mem_text + "\n\n" + thread_context
        except Exception:
            pass

        try:
            if getattr(self, "memory_nuance_enabled", True):
                memory_cues = self._memory_build_conversation_cues(
                    memory_text=memory_preview,
                    memory_meta=memory_meta,
                    target_username=mention_username,
                    mode="reply_decision",
                )
                memory_cues_block = self._memory_format_conversation_cues(memory_cues)
                if memory_cues_block:
                    memory_preview = memory_cues_block + (
                        "\n\n" + memory_preview if memory_preview else ""
                    )
                    memory_injected = True
                    if not subtle_memory_mode:
                        thread_context = memory_cues_block + "\n\n" + thread_context
        except Exception:
            memory_cues = {}
            memory_cues_block = ""

        try:
            self._decision_log(
                {
                    "decision_type": "reply_memory_mode",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "mode": "mention_decision",
                    "memory_prompt_mode": "subtle_forum" if subtle_memory_mode else "legacy",
                    "cross_thread_callback_used": bool(
                        memory_meta.get("cross_thread_callback_candidate")
                    ),
                    "continuity_text": self._decision_compact_text(
                        memory_meta.get("continuity_text"), 320
                    ),
                }
            )
        except Exception:
            pass

        # Proactive affect detection for mention/reply path
        proactive_signal = {
            "is_proactive_high_affect": False,
            "mode": None,
            "confidence": 0.0,
            "reasons": [],
            "dominant_view_detected": False,
        }
        proactive_affect_block = ""
        proactive_triggered = False
        try:
            if getattr(self, "proactive_affect_enabled", True):
                proactive_signal = self._detect_proactive_high_affect_signal(
                    thread_context=thread_context,
                    round_id=tid,
                )
                if proactive_signal.get("is_proactive_high_affect"):
                    proactive_affect_block = self._format_proactive_affect_block(proactive_signal)
                    proactive_triggered = True
        except Exception:
            proactive_affect_block = ""

        # Get current interests as additional signal for the decision model.
        try:
            current_interests, _ = self.__get_interests(tid)
        except Exception:
            current_interests = []

        action = "ignore"
        decision_raw = ""
        decision_choice = None
        options_for_log = []
        decision_prompt_key = "handler_mention_action_decision"
        decision_fallback_reason = ""

        # LLM chooses between reply/upvote/downvote/ignore.
        if not self.prompts:
            action = "ignore"
            decision_fallback_reason = "no_prompts"
        else:
            prompt = self.prompts.get("handler_mention_action_decision")
            if not prompt:
                prompt = prompt_store.get("base_agent__reply__2")

            options = []
            if reply_allowed:
                options.append(("reply", prompt_store.get("base_agent__reply__3")))
            options.extend(
                [
                    ("upvote", "Upvote the mention comment."),
                    ("downvote", "Downvote the mention comment."),
                    ("ignore", "Ignore it and clear the notification."),
                ]
            )
            random.shuffle(options)

            options_text = "\n".join(
                [f"{i}. {opt[0].upper()} - {opt[1]}" for i, opt in enumerate(options, start=1)]
            )
            options_for_log = [{"action": opt[0], "desc": opt[1]} for opt in options]

            interests_str = ", ".join(current_interests) if current_interests else "none"
            reply_block_reasons_str = (
                ", ".join(reply_block_reasons) if reply_block_reasons else "none"
            )

            decision_config = self.__get_fresh_llm_config()
            decision_config["temperature"] = 0.2
            decision_config["max_tokens"] = 30

            u1 = AssistantAgent(
                name=f"{self.name}",
                llm_config=decision_config,
                system_message=self.__effify(
                    self.prompts.get(
                        "agent_roleplay_comments_share",
                        self.prompts.get("agent_roleplay_simple", ""),
                    ),
                    interests=current_interests,
                ),
                # Allow a single LLM response for the decision.
                max_consecutive_auto_reply=1,
            )

            u2 = AssistantAgent(
                name="Handler",
                llm_config=decision_config,
                system_message=self.__effify(
                    self.prompts.get(
                        "handler_instructions_simple",
                        prompt_store.get("base_agent__memory_plan_reply_strategy__1"),
                    )
                ),
                max_consecutive_auto_reply=0,
            )

            u2.initiate_chat(
                u1,
                message=self.__effify(
                    prompt,
                    mention_author=mention_username or "unknown",
                    mention_text=mention_text or "",
                    thread_context=thread_context,
                    interests_str=interests_str,
                    reply_allowed=reply_allowed,
                    reply_block_reasons=reply_block_reasons_str,
                    options=options_text,
                    memory_cues_block=memory_cues_block,
                    memory_scope=(
                        memory_cues.get("scope") if isinstance(memory_cues, dict) else "none"
                    ),
                    memory_callback_hint=(
                        memory_cues.get("callback_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    memory_argument_hint=(
                        memory_cues.get("argument_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    memory_tone_hint=(
                        memory_cues.get("tone_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    proactive_affect_block=proactive_affect_block,
                ),
                silent=True,
                max_turns=1,
            )

            raw = ""
            try:
                raw = u1.chat_messages[u2][-1]["content"].strip()
            except Exception:
                raw = ""
            decision_raw = raw

            u1.reset()
            u2.reset()

            # Prefer strict "number only" output, but be resilient to minor formatting (e.g. "2.").
            m = re.match(r"^\s*(\d+)\s*$", raw) or re.search(r"\b(\d+)\b", raw)
            if m:
                try:
                    choice = int(m.group(1))
                except Exception:
                    choice = None
                decision_choice = choice
                if choice is not None and 1 <= choice <= len(options):
                    action = options[choice - 1][0]
                else:
                    action = "ignore"
            else:
                action = "ignore"

        # Structured decision log (best-effort).
        try:
            self._decision_log(
                {
                    "decision_type": "mention_action_decision",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "prompt_key": decision_prompt_key,
                    "fallback_reason": decision_fallback_reason,
                    "mention_post_id": _pid(post_id),
                    "mention_user_id": (
                        _pid(mention_user_id) if mention_user_id is not None else None
                    ),
                    "mention_username": mention_username,
                    "mention_text": (
                        mention_text
                        if isinstance(mention_text, str)
                        else (str(mention_text) if mention_text is not None else "")
                    ),
                    "thread_root_id": _pid(thread_root_id) if thread_root_id is not None else None,
                    "reply_allowed": bool(reply_allowed),
                    "reply_block_reasons": list(reply_block_reasons),
                    "memory_injected": bool(memory_injected),
                    "context_preview": memory_preview,
                    "memory_search_used": (
                        bool(memory_meta.get("search_used", False))
                        if isinstance(memory_meta, dict)
                        else False
                    ),
                    "memory_tier_c_used": (
                        bool(memory_meta.get("tier_c_used", False))
                        if isinstance(memory_meta, dict)
                        else False
                    ),
                    "memory_retrieved_item_count": (
                        int(memory_meta.get("retrieved_item_count", 0) or 0)
                        if isinstance(memory_meta, dict)
                        else 0
                    ),
                    "memory_scope": (
                        memory_cues.get("scope") if isinstance(memory_cues, dict) else "none"
                    ),
                    "memory_callback_hint": (
                        memory_cues.get("callback_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    "memory_argument_hint": (
                        memory_cues.get("argument_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    "memory_tone_hint": (
                        memory_cues.get("tone_hint") if isinstance(memory_cues, dict) else ""
                    ),
                    "memory_callback_enabled": (
                        bool(memory_cues.get("should_callback", False))
                        if isinstance(memory_cues, dict)
                        else False
                    ),
                    "options": options_for_log,
                    "llm_raw": decision_raw,
                    "parsed_choice": decision_choice,
                    "selected_action": action,
                }
            )
        except Exception:
            pass

        if action == "reply":
            comment_success = self.comment(
                post_id,
                max_length_threads=max_length_thread_reading,
                tid=tid,
                reply_to_username=mention_username,
                reply_to_text=mention_text,
            )
            if not comment_success:
                return

            self.replies_this_round += 1

            if other_user_key is not None:
                self.last_replied_to[other_user_key] = tid
                if thread_root_id is not None:
                    depth_key = (_pid(thread_root_id), other_user_key)
                    self.reply_chain_depths[depth_key] = (
                        self.reply_chain_depths.get(depth_key, 0) + 1
                    )

            return

        if action == "upvote":
            vote_success = self.vote(post_id=post_id, tid=tid, vote_type="like")
            if vote_success and proactive_triggered:
                self._consume_proactive_affect_budget()
            return

        if action == "downvote":
            vote_success = self.vote(post_id=post_id, tid=tid, vote_type="dislike")
            if vote_success and proactive_triggered:
                self._consume_proactive_affect_budget()
            return

        # ignore (or any unknown action): the server already cleared the notification on read
        return

    @log_execution_time
    def reaction(self, post_id: int, tid: int, check_follow=True):
        """
        Generate a reaction to a post/comment.

        :param post_id: the post id
        :param tid: the round id
        :param check_follow: whether to evaluate a follow cascade action
        :return: the response from the service
        """

        post_text = self.__get_post(post_id)

        # Memory context can influence voting/reaction decisions.
        post_text_for_prompt = post_text
        try:
            if getattr(self, "memory_enabled", False):
                other_user_id, other_username = self._memory_get_author_id_and_username(
                    _pid(post_id)
                )
                thread_root_id = self._memory_get_thread_root_id(_pid(post_id))
                query_text = self._memory_build_query_text(
                    "decide reaction: upvote/downvote/neutral",
                    post_text,
                    f"author={other_username or ''}",
                )
                mem_text, _ = self._memory_build_tiered_context(
                    query_text=query_text,
                    other_user_id=other_user_id,
                    thread_root_id=thread_root_id,
                    other_username=other_username,
                    round_id=tid,
                    uncertainty_score=0.65,
                )
                if mem_text:
                    post_text_for_prompt = mem_text + "\n\nTARGET POST:\n" + str(post_text)
        except Exception:
            post_text_for_prompt = post_text

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["handler_instructions_simple"]),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=self.__effify(
                self.prompts["handler_reactions"], post_text=post_text_for_prompt
            ),
            silent=True,
            max_turns=1,
        )

        text = (u1.chat_messages[u2][-1]["content"] or "").replace("!", "")

        u1.reset()
        u2.reset()

        # Be robust to punctuation like "YES." or "NO,".
        tokens = set(re.findall(r"[A-Z]+", text.upper()))

        if "YES" in tokens:
            st = json.dumps(
                {
                    "user_id": self.user_id,
                    "post_id": post_id,
                    "type": "like",
                    "tid": tid,
                }
            )
            flag = "follow"

        elif "NO" in tokens:
            st = json.dumps(
                {
                    "user_id": self.user_id,
                    "post_id": post_id,
                    "type": "dislike",
                    "tid": tid,
                }
            )
            flag = "unfollow"
            # always evaluate unfollow in case of dislike
            self.__evaluate_follow(post_text, post_id, flag, tid)
        elif "NEUTRAL" in tokens:
            try:
                self._decision_log(
                    {
                        "decision_type": "reaction_decision",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "post_id": _pid(post_id),
                        "llm_raw": text,
                        "tokens": sorted(list(tokens))[:20],
                        "selected_action": "neutral",
                    }
                )
            except Exception:
                pass
            return
        else:
            try:
                self._decision_log(
                    {
                        "decision_type": "reaction_decision",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "post_id": _pid(post_id),
                        "llm_raw": text,
                        "tokens": sorted(list(tokens))[:20],
                        "selected_action": "invalid",
                    }
                )
            except Exception:
                pass
            return

        try:
            self._decision_log(
                {
                    "decision_type": "reaction_decision",
                    "run_id": getattr(self, "memory_run_id", None),
                    "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                    "agent_name": getattr(self, "name", None),
                    "tid": _pid(tid),
                    "post_id": _pid(post_id),
                    "llm_raw": text,
                    "tokens": sorted(list(tokens))[:20],
                    "selected_action": "like" if flag == "follow" else "dislike",
                }
            )
        except Exception:
            pass

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/reaction"
        post(f"{api_url}", headers=headers, data=st)

        try:
            self._apply_stress_reward_reaction(
                post_id=post_id,
                reaction_type="like" if flag == "follow" else "dislike",
                tid=tid,
            )
        except Exception as exc:
            logging.warning("stress/reward reaction application failed: %s", exc)

        # Run-scoped memory: record this vote.
        try:
            self._memory_after_vote(
                tid=_pid(tid),
                post_id=_pid(post_id),
                vote_type="like" if flag == "follow" else "dislike",
            )
        except Exception:
            pass

        # evaluate follow only upon explicit request
        if check_follow and flag == "follow":
            self.__evaluate_follow(post_text, post_id, flag, tid)

        # update user interests after reaction
        self.__update_user_interests(post_id, tid)

        if getattr(self, "opinions_enabled", False):
            try:
                self.new_opinions(post_id, tid, post_text)
            except Exception:
                pass

    @log_execution_time
    def report(self, post_id: int, tid: int):
        post_text = self.__get_post(post_id)
        report_type = self._decide_report_type(post_text)
        if report_type is None:
            return None

        st = json.dumps(
            {
                "user_id": self.user_id,
                "post_id": _pid(post_id),
                "type": report_type,
                "tid": _pid(tid),
            }
        )

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        api_url = f"{self.base_url}/report"
        post(f"{api_url}", headers=headers, data=st)
        return report_type

    def vote(self, post_id: int, tid: int, vote_type: str) -> bool:
        """
        Cast an explicit upvote/downvote (like/dislike) without an additional LLM step.

        Intended for mention notification handling where the LLM already decided the action.
        """
        if vote_type not in ("like", "dislike"):
            return False

        st = json.dumps(
            {
                "user_id": self.user_id,
                "post_id": _pid(post_id),
                "type": vote_type,
                "tid": _pid(tid),
            }
        )

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        api_url = f"{self.base_url}/reaction"

        try:
            post(f"{api_url}", headers=headers, data=st)
        except Exception:
            return False

        try:
            self._apply_stress_reward_reaction(post_id=post_id, reaction_type=vote_type, tid=tid)
        except Exception as exc:
            logging.warning("stress/reward vote application failed: %s", exc)

        # Update interests based on the thread root so reactions reinforce topics.
        try:
            api_url = f"{self.base_url}/get_thread_root"
            response = get(
                f"{api_url}", headers=headers, data=json.dumps({"post_id": _pid(post_id)})
            )
            root_id = json.loads(response.__dict__["_content"].decode("utf-8"))
            self.__update_user_interests(root_id, tid)
        except Exception:
            pass

        # Run-scoped memory: record vote + update social card + digest.
        try:
            self._memory_after_vote(tid=_pid(tid), post_id=_pid(post_id), vote_type=str(vote_type))
        except Exception:
            pass

        return True

    @log_execution_time
    def follow(
        self,
        tid: int,
        target: int = None,
        post_id: int = None,
        action="follow",
        reciprocal_check=True,
    ):
        """
        Follow a user

        :param tid: the round id
        :param action: the action, either follow or unfollow
        :param post_id: the post id
        :param post_id: the post id
        :param target: the target user id
        """

        if post_id is not None:
            # YServerReddit /get_user_from_post returns username (string), but /follow expects user_id.
            uid, _uname = self.get_username_from_post(post_id)
            target = uid

        if target is None:
            return

        st = json.dumps(
            {
                "user_id": self.user_id,
                "target": _pid(target),
                "action": action,
                "tid": tid,
            }
        )

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/follow"
        post(f"{api_url}", headers=headers, data=st)
        if reciprocal_check and getattr(self, "simulation_client", None) is not None:
            try:
                self.simulation_client.process_reciprocal_follow_event(
                    actor_agent=self,
                    target_user_id=_pid(target),
                    action=str(action or "").strip().lower(),
                    tid=_pid(tid),
                )
            except Exception:
                pass

    @log_execution_time
    def cast(self, post_id: int, tid: int):
        """
        Cast a voting intention (political simulation)

        :param post_id: the post id
        :param tid: the round id
        :return: the response from the service
        """

        post_text = self.__get_post(post_id)

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=self.llm_config,  # self.llm_config,
            system_message=self.__effify(self.prompts["handler_instructions_simple"]),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=self.__effify(self.prompts["handler_cast"], post_text=post_text),
            silent=True,
            max_turns=1,
        )

        text = u1.chat_messages[u2][-1]["content"].replace("!", "").upper()

        u1.reset()
        u2.reset()

        data = {
            "user_id": self.user_id,
            "post_id": post_id,
            "content_type": "Post",
            "tid": tid,
            "content_id": post_id,
        }

        if protocol_tokens.has_token(text, protocol_tokens.RIGHT):
            data["vote"] = "R"
            st = json.dumps(data)

        elif protocol_tokens.has_token(text, protocol_tokens.LEFT):
            data["vote"] = "D"
            st = json.dumps(data)

        elif protocol_tokens.has_token(text, protocol_tokens.NONE):
            data["vote"] = "U"
            st = json.dumps(data)
        else:
            return

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/cast_preference"
        post(f"{api_url}", headers=headers, data=st)

    def __evaluate_follow(self, post_text, post_id, action, tid):
        """
        Evaluate a follow action.

        :param post_text: the post text
        :param post_id: the post id
        :param action: the action, either follow or unfollow
        :param tid: the round id
        :return: the response from the service
        """

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["handler_instructions_simple"]),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=self.__effify(
                self.prompts["handler_follow"], post_text=post_text, action=action
            ),
            silent=True,
            max_turns=1,
        )

        text = (u1.chat_messages[u2][-1]["content"] or "").replace("!", "")

        u1.reset()
        u2.reset()

        tokens = set(re.findall(r"[A-Z]+", text.upper()))
        if "YES" in tokens:
            if action == "follow":
                # follow with a probability of 0.2 (@ToDo: make this a parameter?)
                if np.random.rand() < 0.2:
                    self.follow(post_id=post_id, action=action, tid=tid)
                    return action
            else:
                self.follow(post_id=post_id, action=action, tid=tid)
                return action
        else:
            return None

    def __get_thread(self, post_id: int, max_tweets=None):
        """
        Get the thread of a post.

        :param post_id: The post id to get the thread.
        :param max_tweets: The maximum number of tweets to read for context.
        """
        api_url = f"{self.base_url}/post_thread"

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        params = {"post_id": post_id}
        st = json.dumps(params)
        response = post(f"{api_url}", headers=headers, data=st)

        res = json.loads(response.__dict__["_content"].decode("utf-8"))

        if max_tweets is not None and len(res) > max_tweets:
            return res[-max_tweets:]

        return res

    def __get_thread_tree(self, post_id: int, limit: int = None):
        """
        Fetch a structured thread representation for sequential traversal (tree order).

        Server response schema (200):
          {
            "status": 200,
            "thread_root_id": <int>,
            "posts": [
              {"post_id":int,"comment_to":int|null,"user_id":int,"username":str,
               "text":str,"round":int|null,"reaction_count":int}
            ]
          }
        """
        api_url = f"{self.base_url}/get_thread_tree"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if limit is None:
            limit = getattr(self, "thread_browse_max_nodes", 400) or 400
        st = json.dumps({"post_id": _pid(post_id), "limit": int(limit)})
        response = post(f"{api_url}", headers=headers, data=st)
        return json.loads(response.__dict__["_content"].decode("utf-8"))

    def __get_post(self, post_id: int):
        """
        Get the thread of a post.

        :param post_id: The post id to get the thread.
        :return: the post
        """
        api_url = f"{self.base_url}/get_post"

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        params = {"post_id": post_id}
        st = json.dumps(params)
        response = post(f"{api_url}", headers=headers, data=st)

        res = json.loads(response.__dict__["_content"].decode("utf-8"))
        return res

    def __get_interests(self, tid):
        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        # current round
        if tid == -1:
            # get last round id
            api_url = f"{self.base_url}/current_time"
            response = get(f"{api_url}", headers=headers)
            data = json.loads(response.__dict__["_content"].decode("utf-8"))
            tid = int(data["id"])

        api_url = f"{self.base_url}/get_user_interests"

        data = {
            "user_id": self.user_id,
            "round_id": tid,
            "n_interests": (
                self.interests if isinstance(self.interests, int) else len(self.interests)
            ),
            "time_window": self.attention_window,
        }
        response = get(f"{api_url}", headers=headers, data=json.dumps(data))
        data = json.loads(response.__dict__["_content"].decode("utf-8"))
        try:
            # exactly one topic per post, drawn with probability ~ interaction count (moving window)
            selected = [pick_topic_index(data)]

            interests = [data[i]["topic"] for i in selected]
            interests_id = [data[i]["id"] for i in selected]
        except:
            return [], []

        return interests, interests_id

    def __update_user_interests(self, post_id, tid):
        """
        Update the user interests based on the post topics.

        :param post_id: id of the post
        :param tid: round id
        """
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        api_url = f"{self.base_url}/get_post_topics"
        data = {"post_id": post_id}
        response = get(f"{api_url}", headers=headers, data=json.dumps(data))
        data = json.loads(response.__dict__["_content"].decode("utf-8"))
        if len(data) > 0:
            api_url = f"{self.base_url}/set_user_interests"
            data = {"user_id": self.user_id, "interests": data, "round": tid}
            post(f"{api_url}", headers=headers, data=json.dumps(data))

    def get_user_from_post(self, post_id: int):
        """
        Get the user from a post.

        :param post_id: The post id to get the user.
        :return: the user
        """
        api_url = f"{self.base_url}/get_user_from_post"

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        params = {"post_id": post_id}
        st = json.dumps(params)
        response = post(f"{api_url}", headers=headers, data=st)

        res = json.loads(response.__dict__["_content"].decode("utf-8"))
        return res

    def get_username_from_post(self, post_id: int):
        """
        Get the author's user id and username for a post/comment.

        External Reddit servers historically returned only a username for /get_user_from_post.
        This helper prefers /get_username_from_post (status + user_id + username) but falls
        back to /get_user_from_post + /get_user_id.

        :param post_id: The post id to get the author for.
        :return: (user_id, username)
        """
        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        # Preferred: new endpoint returns both id + username
        try:
            api_url = f"{self.base_url}/get_username_from_post"
            st = json.dumps({"post_id": _pid(post_id)})
            response = post(f"{api_url}", headers=headers, data=st)
            payload = json.loads(response.__dict__["_content"].decode("utf-8"))
            if isinstance(payload, dict) and payload.get("status") == 200:
                uid = payload.get("user_id")
                uname = payload.get("username")
                try:
                    uid = _pid(uid) if uid is not None else None
                except (TypeError, ValueError):
                    uid = None
                if not isinstance(uname, str) or not uname:
                    uname = None
                return uid, uname
        except Exception:
            pass

        # Fallback: old endpoint returns username only
        uname = None
        try:
            uname = self.get_user_from_post(post_id)
        except Exception:
            uname = None

        uid = None
        if isinstance(uname, str) and uname:
            try:
                api_url = f"{self.base_url}/get_user_id"
                st = json.dumps({"username": uname})
                response = post(f"{api_url}", headers=headers, data=st)
                payload = json.loads(response.__dict__["_content"].decode("utf-8"))
                if isinstance(payload, dict):
                    uid = payload.get("id")
                    try:
                        uid = _pid(uid) if uid is not None else None
                    except (TypeError, ValueError):
                        uid = None
            except Exception:
                uid = None

        return uid, uname if isinstance(uname, str) and uname else None

    def _resolve_forum_reply_target_meta(
        self,
        *,
        post_id: int,
        thread_root_id: int = None,
        reply_depth: int = None,
        reply_to_text: str = "",
    ):
        try:
            root_id = _pid(thread_root_id) if thread_root_id is not None else _pid(post_id)
        except Exception:
            root_id = _pid(post_id)
        fallback_depth = (
            int(reply_depth) if reply_depth is not None else (0 if _pid(post_id) == root_id else 1)
        )
        fallback_node = {
            "post_id": _pid(post_id),
            "comment_to": -1 if _pid(post_id) == root_id else root_id,
            "text": reply_to_text or "",
        }
        fallback_meta = self._analyze_forum_reply_target(
            fallback_node, fallback_depth, thread_root_id=root_id
        )

        try:
            tree = self.__get_thread_tree(
                root_id, limit=getattr(self, "thread_browse_max_nodes", 400)
            )
            if not isinstance(tree, dict) or tree.get("status") != 200 or not tree.get("posts"):
                return fallback_meta
            maps = self._build_thread_analysis_maps(
                tree.get("posts") or [], tree.get("thread_root_id")
            )
            target_node = maps["node_by_id"].get(_pid(post_id))
            if not isinstance(target_node, dict):
                return fallback_meta
            depth = maps["depth_by_post_id"].get(_pid(post_id), fallback_depth)
            return self._analyze_forum_reply_target(
                target_node,
                int(depth or 0),
                thread_root_id=tree.get("thread_root_id"),
                node_by_id=maps["node_by_id"],
                children_by_parent=maps["children_by_parent"],
                ordered_nodes=maps["ordered_nodes"],
                ordered_index=maps["ordered_index"],
            )
        except Exception:
            return fallback_meta

    def _select_comment_target_via_thread_browse(self, seed_post_id: int, tid: int):
        """
        Human-like sequential thread browsing.

        Returns:
            dict with keys: post_id, username, text
            or None if the agent decides not to comment.
        """
        mode = getattr(self, "thread_browse_mode", "hybrid_llm") or "hybrid_llm"
        mode_lower = str(mode).lower()
        if mode_lower in ["off", "disabled", "none"]:
            return {"post_id": _pid(seed_post_id), "username": None, "text": None}
        # "hybrid_llm": heuristic shortlist + LLM final choice
        # "llm": LLM chooses comment target directly from the sequentially-read window (no heuristic filtering)
        use_heuristic = mode_lower in ["hybrid_llm", "hybrid", "hybrid-llm"]

        # Fetch thread tree from server (fallback to seed if unavailable).
        tree = None
        try:
            tree = self.__get_thread_tree(
                _pid(seed_post_id), limit=getattr(self, "thread_browse_max_nodes", 400)
            )
        except Exception:
            tree = None

        if not isinstance(tree, dict) or tree.get("status") != 200 or not tree.get("posts"):
            return {"post_id": _pid(seed_post_id), "username": None, "text": None}

        thread_root_id = tree.get("thread_root_id")
        posts = tree.get("posts") or []

        # Thread comment cap: if thread already has too many comments, skip commenting entirely.
        max_comments_per_thread = int(getattr(self, "max_comments_per_thread", 0) or 0)
        if max_comments_per_thread > 0 and len(posts) >= max_comments_per_thread:
            logging.info(
                "[%s] Thread %s has %d comments (cap %d) — skipping comment",
                self.name,
                thread_root_id,
                len(posts),
                max_comments_per_thread,
            )
            return None

        thread_maps = self._build_thread_analysis_maps(posts, thread_root_id)
        ordered = thread_maps.get("ordered_pairs") or []
        if not ordered:
            return {"post_id": _pid(seed_post_id), "username": None, "text": None}

        browse_memory_context = ""
        browse_memory_meta = {"usage": "none"}
        try:
            if getattr(self, "memory_enabled", False) and thread_root_id is not None:
                browse_memory_context, browse_memory_meta = (
                    self._memory_build_thread_browse_context(
                        thread_root_id=_pid(thread_root_id),
                        tid=_pid(tid),
                    )
                )
        except Exception:
            browse_memory_context = ""
            browse_memory_meta = {"usage": "none"}

        # Interests for decision prompt and heuristics.
        try:
            current_interests, _ = self.__get_interests(tid)
        except Exception:
            current_interests = []
        interests_lower = [
            str(x).strip().lower() for x in (current_interests or []) if str(x).strip()
        ]
        relationship_priority_enabled = bool(
            getattr(self, "memory_relationship_priority_enabled", True)
        )
        low_toxicity_trust_gate_applied = bool(
            relationship_priority_enabled and self._memory_is_low_toxicity_profile()
        )
        trust_gate_threshold = float(getattr(self, "memory_trust_gate_threshold", 0.15) or 0.15)
        alignment_gate_threshold = float(
            getattr(self, "memory_alignment_gate_threshold", 0.0) or 0.0
        )
        max_priority_targets = int(
            getattr(self, "memory_relationship_priority_max_targets", 3) or 3
        )
        relationship_signal_cache = {}

        # Shortlist candidates as we read. Map: post_id -> (score, node, depth, seen_idx)
        shortlist = {}

        def _update_shortlist(node: dict, depth: int, seen_idx: int):
            try:
                pid = _pid(node.get("post_id"))
            except Exception:
                return
            score = self._thread_browse_score(node, depth, interests_lower)
            if score <= -1e6:
                return
            prev = shortlist.get(pid)
            if prev is None or score > prev[0]:
                shortlist[pid] = (score, node, depth, seen_idx)

        chunk_size = int(getattr(self, "thread_browse_chunk_size", 20) or 20)
        top_k = int(getattr(self, "thread_browse_top_k", 6) or 6)
        max_steps = int(getattr(self, "thread_browse_max_llm_steps", 3) or 3)
        snippet_chars = int(getattr(self, "thread_browse_snippet_chars", 220) or 220)
        context_window = int(getattr(self, "thread_browse_context_window", 30) or 30)

        # Track what we've "read". Keep only the last context_window lines/nodes.
        read_lines = []
        read_nodes = []  # recent window of (node, depth) for LLM-only mode

        cursor = 0
        step = 0

        while cursor < len(ordered) and step < max_steps:
            chunk = ordered[cursor : cursor + chunk_size]
            cursor += chunk_size
            step += 1

            # Update read log + shortlist from this chunk.
            for i, (node, depth) in enumerate(chunk):
                line = self._format_thread_browse_line(node, depth, snippet_chars)
                read_lines.append(line)
                read_nodes.append({"node": node, "depth": depth})
                if len(read_lines) > context_window:
                    read_lines = read_lines[-context_window:]
                    read_nodes = read_nodes[-context_window:]
                if use_heuristic:
                    _update_shortlist(node, depth, seen_idx=(cursor - len(chunk) + i))

            # Build candidate list.
            candidates = []
            if use_heuristic:
                ranked = sorted(
                    shortlist.items(), key=lambda kv: (kv[1][0], kv[1][3]), reverse=True
                )
                for pid, (score, node, depth, seen_idx) in ranked[:top_k]:
                    candidates.append(
                        {"post_id": pid, "node": node, "depth": depth, "score": score}
                    )
            else:
                # No heuristic bias: expose recently-read comments as potential reply targets.
                seen_pids = set()
                max_abs_depth_llm = int(getattr(self, "max_absolute_reply_depth", 0) or 0)
                for rn in reversed(read_nodes):
                    n = rn.get("node") or {}
                    try:
                        pid = _pid(n.get("post_id"))
                    except Exception:
                        continue
                    if pid in seen_pids:
                        continue
                    # Skip nodes at or beyond absolute depth limit
                    node_depth = int(rn.get("depth", 0))
                    if max_abs_depth_llm > 0 and node_depth >= max_abs_depth_llm:
                        continue
                    seen_pids.add(pid)
                    candidates.append(
                        {"post_id": pid, "node": n, "depth": node_depth, "score": 0.0}
                    )

            candidates, filter_stats = self._filter_forum_browse_candidates(
                candidates,
                thread_root_id=thread_root_id,
                node_by_id=thread_maps.get("node_by_id"),
                children_by_parent=thread_maps.get("children_by_parent"),
                ordered_nodes=thread_maps.get("ordered_nodes"),
                ordered_index=thread_maps.get("ordered_index"),
            )

            priority_post_ids = set()
            priority_targets_for_log = []
            options_priority_buckets_for_log = []

            if relationship_priority_enabled and candidates:
                ranked_targets = []
                for c in candidates:
                    n = c.get("node") or {}
                    try:
                        uid = _pid(n.get("user_id"))
                    except Exception:
                        uid = None
                    if uid is None:
                        c["relationship_signal"] = {}
                        c["priority_score"] = float(c.get("score") or 0.0)
                        c["priority_eligible"] = False
                        continue

                    signal = relationship_signal_cache.get(uid)
                    if not isinstance(signal, dict):
                        signal = self._memory_get_relationship_signal_for_user(uid, _pid(tid))
                        relationship_signal_cache[uid] = signal

                    trust_score = float(signal.get("trust_score", 0.0) or 0.0)
                    affinity_score = float(signal.get("affinity_score", 0.0) or 0.0)
                    conflict_score = float(signal.get("conflict_score", 0.0) or 0.0)
                    recency_score = float(signal.get("recency_score", 0.0) or 0.0)
                    interaction_norm = float(signal.get("interaction_norm", 0.0) or 0.0)
                    relation_energy = max(
                        abs(affinity_score), abs(conflict_score), abs(trust_score)
                    )

                    if low_toxicity_trust_gate_applied:
                        trust_ok = trust_score >= trust_gate_threshold
                        align_ok = affinity_score >= alignment_gate_threshold
                        priority_eligible = bool(trust_ok and align_ok and interaction_norm > 0.0)
                        priority_score = (
                            1.7 * trust_score
                            + 1.4 * affinity_score
                            + 0.8 * recency_score
                            + 0.5 * interaction_norm
                            - 0.9 * max(0.0, conflict_score)
                        )
                    else:
                        trust_ok = True
                        align_ok = True
                        priority_eligible = bool(interaction_norm > 0.0 or relation_energy > 0.10)
                        priority_score = (
                            1.0 * interaction_norm + 0.8 * recency_score + 0.7 * relation_energy
                        )

                    c["relationship_signal"] = signal
                    c["priority_score"] = float(priority_score)
                    c["priority_eligible"] = bool(priority_eligible)
                    c["priority_reason"] = (
                        "low_toxicity_trust_gate"
                        if low_toxicity_trust_gate_applied
                        else "toxicity_relaxed_gate"
                    )
                    c["priority_gate_passed"] = bool(trust_ok and align_ok)

                    ranked_targets.append(c)

                ranked_targets = sorted(
                    ranked_targets,
                    key=lambda item: (
                        0 if item.get("priority_eligible") else 1,
                        -float(item.get("priority_score") or 0.0),
                        -float(item.get("score") or 0.0),
                    ),
                )
                for c in ranked_targets:
                    if len(priority_post_ids) >= max_priority_targets:
                        break
                    if not c.get("priority_eligible"):
                        continue
                    try:
                        priority_post_ids.add(_pid(c.get("post_id")))
                    except Exception:
                        continue
                    signal = (
                        c.get("relationship_signal")
                        if isinstance(c.get("relationship_signal"), dict)
                        else {}
                    )
                    priority_targets_for_log.append(
                        {
                            "post_id": c.get("post_id"),
                            "username": (c.get("node") or {}).get("username"),
                            "user_id": (c.get("node") or {}).get("user_id"),
                            "priority_score": round(float(c.get("priority_score") or 0.0), 4),
                            "trust_score": round(float(signal.get("trust_score") or 0.0), 4),
                            "affinity_score": round(float(signal.get("affinity_score") or 0.0), 4),
                            "conflict_score": round(float(signal.get("conflict_score") or 0.0), 4),
                            "interaction_norm": round(
                                float(signal.get("interaction_norm") or 0.0), 4
                            ),
                            "behavior_labels": (
                                signal.get("behavior_labels")
                                if isinstance(signal.get("behavior_labels"), list)
                                else []
                            ),
                        }
                    )

                if priority_post_ids:

                    def _priority_bucket_for_candidate(item):
                        try:
                            return 0 if _pid(item.get("post_id")) in priority_post_ids else 1
                        except Exception:
                            return 1

                    candidates = sorted(
                        candidates,
                        key=lambda item: (
                            _priority_bucket_for_candidate(item),
                            -float(item.get("priority_score") or 0.0),
                            -float(item.get("score") or 0.0),
                        ),
                    )
            restrict_comment_options_to_priority = bool(
                low_toxicity_trust_gate_applied and bool(priority_post_ids)
            )
            filtered_non_priority_candidates = 0

            # If we can't use the LLM (no prompts), fallback to best heuristic candidate.
            if not getattr(self, "prompts", None):
                if candidates:
                    best = candidates[0]["node"]
                    return {
                        "post_id": _pid(best.get("post_id")),
                        "username": best.get("username"),
                        "text": best.get("text"),
                    }
                return {"post_id": _pid(seed_post_id), "username": None, "text": None}

            prompt = self.prompts.get("handler_thread_browse_decision")
            if not prompt:
                prompt = prompt_store.get("base_agent__select_comment_target_via_thread_browse__1")

            scan_snippets = "\n".join(read_lines)
            if browse_memory_context:
                scan_snippets = browse_memory_context + "\n\n" + scan_snippets

            try:
                self._decision_log(
                    {
                        "decision_type": "browse_memory_usage",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "thread_root_id": (
                            _pid(thread_root_id) if thread_root_id is not None else None
                        ),
                        "usage": browse_memory_meta.get("usage") or "none",
                    }
                )
            except Exception:
                pass

            options = []
            # On the final decision step, force a stop-or-comment choice (no infinite reading).
            if cursor < len(ordered) and step < max_steps:
                options.append({"type": "continue"})
            options.append({"type": "stop"})

            for c in candidates:
                n = c["node"]
                try:
                    pid = _pid(n.get("post_id"))
                except Exception:
                    continue
                # Prevent replying to self just in case.
                try:
                    if n.get("user_id") == getattr(self, "user_id", None):
                        continue
                except Exception:
                    pass
                if restrict_comment_options_to_priority and pid not in priority_post_ids:
                    filtered_non_priority_candidates += 1
                    continue
                options.append(
                    {
                        "type": "comment",
                        "post_id": pid,
                        "username": n.get("username"),
                        "text": n.get("text"),
                    }
                )

            candidate_by_post = {}
            for c in candidates:
                try:
                    candidate_by_post[_pid(c.get("post_id"))] = c
                except Exception:
                    continue

            shuffle_temperature = float(
                getattr(self, "memory_option_shuffle_temperature", 0.35) or 0.35
            )
            indexed_options = []
            for idx, opt in enumerate(options):
                opt_type = str(opt.get("type") or "")
                post_id = opt.get("post_id")
                if opt_type == "comment":
                    try:
                        pid = _pid(post_id)
                    except Exception:
                        pid = None
                    cand = candidate_by_post.get(pid) if pid is not None else None
                    if pid is not None and pid in priority_post_ids:
                        bucket = 0
                        base_rank = -float((cand or {}).get("priority_score") or 0.0)
                    else:
                        bucket = 1
                        base_rank = -float((cand or {}).get("score") or 0.0)
                else:
                    bucket = 2
                    base_rank = 0.0

                jitter = random.random() * shuffle_temperature if shuffle_temperature > 0 else 0.0
                indexed_options.append((bucket, base_rank + jitter, idx, opt))
                priority_score_for_log = 0.0
                if opt_type == "comment":
                    try:
                        priority_score_for_log = float(
                            candidate_by_post.get(_pid(post_id), {}).get("priority_score") or 0.0
                        )
                    except Exception:
                        priority_score_for_log = 0.0
                options_priority_buckets_for_log.append(
                    {
                        "type": opt_type,
                        "post_id": post_id,
                        "bucket": int(bucket),
                        "priority_score": round(priority_score_for_log, 4),
                    }
                )

            options = [
                row[3] for row in sorted(indexed_options, key=lambda row: (row[0], row[1], row[2]))
            ]

            def _opt_line(opt):
                if opt["type"] == "continue":
                    return "CONTINUE - keep reading more of the thread."
                if opt["type"] == "stop":
                    return "STOP - stop reading without commenting."
                # comment
                uname = (opt.get("username") or "unknown").strip()
                txt = (opt.get("text") or "").strip()
                if snippet_chars and len(txt) > snippet_chars:
                    txt = txt[: snippet_chars - 3].rstrip() + "..."
                return prompt_store.prompt(
                    "base_agent__opt_line__1",
                    v1=opt.get("post_id"),
                    uname=uname,
                    txt=txt,
                )

            options_text = "\n".join(
                [f"{i}. {_opt_line(opt)}" for i, opt in enumerate(options, start=1)]
            )
            interests_str = ", ".join(current_interests) if current_interests else "none"

            decision_config = self.__get_fresh_llm_config()
            decision_config["temperature"] = 0.2
            decision_config["max_tokens"] = 40

            u1 = AssistantAgent(
                name=f"{self.name}",
                llm_config=decision_config,
                system_message=self.__effify(
                    self.prompts.get(
                        "agent_roleplay_comments_share",
                        self.prompts.get("agent_roleplay_simple", ""),
                    ),
                    interests=current_interests,
                ),
                # Must allow a single LLM response; otherwise u1 never replies and we only see the prompt.
                max_consecutive_auto_reply=1,
            )

            u2 = AssistantAgent(
                name="Handler",
                llm_config=decision_config,
                system_message=self.__effify(
                    self.prompts.get(
                        "handler_instructions_simple",
                        prompt_store.get("base_agent__memory_plan_reply_strategy__1"),
                    )
                ),
                max_consecutive_auto_reply=0,
            )

            # Dominant view detection for thread browse context
            dominant_view_block = ""
            try:
                if getattr(self, "proactive_affect_enabled", True):
                    dom = self._detect_dominant_view_pressure(scan_snippets)
                    if dom.get("dominant_view_detected"):
                        profile = self._build_persona_affect_profile()
                        if profile.get("disagree_propensity", 0) > 0.4:
                            dominant_view_block = (
                                "This thread shows strong consensus. "
                                "Your personality may drive you to challenge or probe."
                            )
            except Exception:
                dominant_view_block = ""

            u2.initiate_chat(
                u1,
                message=self.__effify(
                    prompt,
                    subreddit_vibe=getattr(self, "subreddit_vibe", "") or "",
                    interests_str=interests_str,
                    scan_snippets=scan_snippets,
                    options=options_text,
                    dominant_view_block=dominant_view_block,
                ),
                silent=True,
                max_turns=1,
            )

            raw = ""
            try:
                raw = u1.chat_messages[u2][-1]["content"].strip()
            except Exception:
                raw = ""

            u1.reset()
            u2.reset()

            # Prefer strict "number only" output, but be resilient to minor formatting (e.g. "2.").
            m = re.match(r"^\s*(\d+)\s*$", raw) or re.search(r"\b(\d+)\b", raw)
            choice = None
            if m:
                try:
                    choice = int(m.group(1))
                except Exception:
                    choice = None

            # Structured decision log (best-effort) before acting.
            try:
                options_for_log = []
                for opt in options:
                    if opt.get("type") == "comment":
                        options_for_log.append(
                            {
                                "type": "comment",
                                "post_id": opt.get("post_id"),
                                "username": opt.get("username"),
                            }
                        )
                    else:
                        options_for_log.append({"type": opt.get("type")})

                cand_for_log = []
                for c in candidates[: min(len(candidates), top_k)]:
                    n = c.get("node") or {}
                    signal = (
                        c.get("relationship_signal")
                        if isinstance(c.get("relationship_signal"), dict)
                        else {}
                    )
                    quality_meta = (
                        c.get("quality_meta") if isinstance(c.get("quality_meta"), dict) else {}
                    )
                    cand_for_log.append(
                        {
                            "post_id": n.get("post_id"),
                            "username": n.get("username"),
                            "user_id": n.get("user_id"),
                            "score": c.get("score"),
                            "depth": c.get("depth"),
                            "priority_score": c.get("priority_score"),
                            "priority_eligible": bool(c.get("priority_eligible", False)),
                            "trust_score": signal.get("trust_score"),
                            "affinity_score": signal.get("affinity_score"),
                            "conflict_score": signal.get("conflict_score"),
                            "interaction_norm": signal.get("interaction_norm"),
                            "low_substance": bool(quality_meta.get("low_substance")),
                            "generic_crowd_reaction": bool(
                                quality_meta.get("generic_crowd_reaction")
                            ),
                            "redundant_branch": bool(quality_meta.get("redundant_branch")),
                            "reply_depth": quality_meta.get("reply_depth"),
                        }
                    )

                valid = bool(choice is not None and 1 <= choice <= len(options))
                selected_for_log = None
                if valid:
                    opt = options[choice - 1]
                    if opt.get("type") == "comment":
                        selected_for_log = {
                            "type": "comment",
                            "post_id": opt.get("post_id"),
                            "username": opt.get("username"),
                        }
                    else:
                        selected_for_log = {"type": opt.get("type")}

                self._decision_log(
                    {
                        "decision_type": "thread_browse_decision",
                        "run_id": getattr(self, "memory_run_id", None),
                        "agent_user_id": int(getattr(self, "user_id", -1) or -1),
                        "agent_name": getattr(self, "name", None),
                        "tid": _pid(tid),
                        "browse_mode": getattr(self, "thread_browse_mode", None),
                        "heuristic_shortlist": bool(use_heuristic),
                        "thread_root_id": (
                            _pid(thread_root_id) if thread_root_id is not None else None
                        ),
                        "seed_post_id": _pid(seed_post_id),
                        "step": int(step),
                        "cursor": int(cursor),
                        "ordered_len": int(len(ordered)),
                        "scan_snippets": scan_snippets,
                        "candidates": cand_for_log,
                        "options": options_for_log,
                        "relationship_priority_enabled": bool(relationship_priority_enabled),
                        "low_toxicity_trust_gate_applied": bool(low_toxicity_trust_gate_applied),
                        "restrict_comment_options_to_priority": bool(
                            restrict_comment_options_to_priority
                        ),
                        "filtered_non_priority_candidates": int(filtered_non_priority_candidates),
                        "filtered_low_substance_candidates": int(
                            filter_stats.get("filtered_low_substance_candidates", 0)
                        ),
                        "filtered_redundant_candidates": int(
                            filter_stats.get("filtered_redundant_candidates", 0)
                        ),
                        "priority_targets": priority_targets_for_log,
                        "options_priority_buckets": options_priority_buckets_for_log,
                        "llm_raw": raw,
                        "parsed_choice": choice,
                        "valid_choice": valid,
                        "selected": selected_for_log,
                    }
                )
            except Exception:
                pass

            if choice is None or not (1 <= choice <= len(options)):
                # Default: keep reading if possible, else stop.
                if cursor < len(ordered) and step < max_steps:
                    continue
                return None

            selected = options[choice - 1]

            if selected["type"] == "continue":
                continue
            if selected["type"] == "stop":
                return None
            if selected["type"] == "comment":
                selected_quality = {}
                try:
                    selected_quality = (
                        candidate_by_post.get(_pid(selected.get("post_id"))).get("quality_meta")
                        or {}
                    )
                except Exception:
                    selected_quality = {}
                return {
                    "post_id": _pid(selected.get("post_id")),
                    "username": selected.get("username"),
                    "text": selected.get("text"),
                    "depth": selected_quality.get("reply_depth"),
                    "quality_meta": selected_quality,
                }

        return None

    def _extract_last_thread_message(self, thread_text: str):
        if not isinstance(thread_text, str) or not thread_text.strip():
            return "", ""
        lines = [ln.strip() for ln in thread_text.splitlines() if str(ln).strip()]
        for line in reversed(lines):
            parsed = re.match(r"^@?([^\s]+)\s*-\s*(.+)$", line)
            if parsed:
                return parsed.group(2).strip(), parsed.group(1).strip().lstrip("@")
        return lines[-1].strip(), ""

    def _memory_use_subtle_prompt_mode(self):
        return (
            str(getattr(self, "memory_prompt_mode", "legacy") or "").strip().lower()
            == "subtle_forum"
        )

    @staticmethod
    def _build_effective_affect_signal(reactive: dict, proactive: dict) -> dict:
        """Merge reactive + proactive affect signals into one unified signal."""
        reactive = reactive if isinstance(reactive, dict) else {}
        proactive = proactive if isinstance(proactive, dict) else {}
        is_reactive = bool(reactive.get("is_high_affect"))
        is_proactive = bool(proactive.get("is_proactive_high_affect"))
        mode = proactive.get("mode") if is_proactive else ("reactive" if is_reactive else None)
        return {
            "is_high_affect": is_reactive or is_proactive,
            "reactive": reactive,
            "proactive": proactive,
            "mode": mode,
            "dominant_view_detected": bool(proactive.get("dominant_view_detected")),
        }

    def _memory_get_thread_root_id(self, post_id: int):
        try:
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            api_url = f"{self.base_url}/get_thread_root"
            response = get(
                f"{api_url}",
                headers=headers,
                data=json.dumps({"post_id": _pid(post_id)}),
            )
            root_id = json.loads(response.__dict__["_content"].decode("utf-8"))
            return _pid(root_id)
        except Exception:
            return None

    def _memory_get_author_id_and_username(self, post_id: int):
        """
        Return (user_id, username) for a post/comment. Best-effort.
        """
        try:
            uid, uname = self.get_username_from_post(_pid(post_id))
            try:
                uid = _pid(uid) if uid is not None else None
            except Exception:
                uid = None
            if uname is not None:
                try:
                    uname = str(uname).strip().lstrip("@")
                except Exception:
                    uname = None
            return uid, uname
        except Exception:
            pass

        try:
            uname = self.get_user_from_post(_pid(post_id))
            if uname is not None:
                uname = str(uname).strip().lstrip("@")
        except Exception:
            uname = None

        return None, uname

    def _memory_get_recent_root_posts(self, *, tid: int, limit: int = 24, rounds_back: int = 12):
        try:
            current_round = _pid(tid)
        except Exception:
            current_round = 0

        try:
            candidate_ids = json.loads(self.read()) or []
        except Exception:
            candidate_ids = []

        rows = []
        seen_root_ids = set()

        for candidate_id in candidate_ids:
            try:
                post_id = _pid(candidate_id)
            except Exception:
                continue

            root_id = self._memory_get_thread_root_id(post_id)
            if root_id is None:
                root_id = post_id
            try:
                root_id = _pid(root_id)
            except Exception:
                continue
            if root_id in seen_root_ids:
                continue

            try:
                tree = self.__get_thread_tree(root_id, limit=1)
            except Exception:
                continue
            if not isinstance(tree, dict):
                continue

            posts = tree.get("posts") or []
            root_post = None
            for post_row in posts:
                try:
                    if _pid(post_row.get("post_id")) == root_id:
                        root_post = post_row
                        break
                except Exception:
                    continue
            if root_post is None and posts:
                root_post = posts[0]
            if not isinstance(root_post, dict):
                continue

            row_round = root_post.get("round")
            try:
                row_round = int(row_round)
            except Exception:
                row_round = current_round

            rows.append(
                {
                    "id": root_id,
                    "round": row_round,
                    "user_id": root_post.get("user_id"),
                    "news_id": None,
                    "image_post_id": None,
                    "image_id": None,
                    "tweet": root_post.get("text") or "",
                }
            )
            seen_root_ids.add(root_id)
            if len(rows) >= int(limit or 24):
                break

        rows.sort(
            key=lambda row: (
                -int(row.get("round") or current_round),
                0,
            )
        )
        return rows

    def _memory_parse_root_post_text(self, text_value: str):
        raw_text = str(text_value or "").strip()
        if not raw_text:
            return {"title": "", "body": "", "combined": ""}
        validation = self._validate_structured_post_text(raw_text)
        if validation.get("valid"):
            title = (validation.get("title") or "").strip()
            body = (validation.get("body") or "").strip()
            combined = " ".join([part for part in [title, body] if part]).strip()
            return {"title": title, "body": body, "combined": combined}
        if raw_text.lower().startswith("title:"):
            body_parts = raw_text.split("\n", 1)
            title = body_parts[0][6:].strip()
            body = body_parts[1].strip() if len(body_parts) > 1 else ""
            combined = " ".join([part for part in [title, body] if part]).strip()
            return {"title": title, "body": body, "combined": combined}
        raw = re.sub(r"\s+", " ", raw_text)
        parts = raw_text.split("\n\n", 1)
        title = parts[0].replace("TITLE:", "").strip() if parts else raw[:120]
        body = parts[1].strip() if len(parts) > 1 else raw
        combined = " ".join([part for part in [title, body] if part]).strip()
        return {"title": title, "body": body, "combined": combined}

    def _post_root_origin_kind(self, row: dict) -> str:
        if not isinstance(row, dict):
            return "text_post"
        if (row.get("news_id") or -1) not in (-1, 0, None):
            return "share_link"
        if (row.get("image_post_id") or -1) not in (-1, 0, None) or (
            row.get("image_id") or -1
        ) not in (-1, 0, None):
            return "share_image"
        return "text_post"

    def _post_topic_fingerprint(self, text_value: str):
        parsed = self._memory_parse_root_post_text(text_value or "")
        combined = (parsed.get("combined") or "").lower()
        entity_matches = re.findall(r"'([^']+)'|\"([^\"]+)\"", text_value or "")
        entities = []
        for left, right in entity_matches:
            value = re.sub(r"\s+", " ", (left or right or "").strip().lower())
            if value:
                entities.append(value)
        title = (parsed.get("title") or "").lower()
        if title.startswith("title:"):
            title = title[6:].strip()
        tokens = [
            tok
            for tok in re.findall(r"[a-z0-9]+", combined)
            if len(tok) >= 3 and tok not in _MEMORY_CALLBACK_STOPWORDS
        ]
        return {
            "title": title,
            "tokens": tokens[:24],
            "entities": entities[:4],
            "combined": combined,
        }

    def _post_topic_overlap_score(self, left: dict, right: dict) -> float:
        if not isinstance(left, dict) or not isinstance(right, dict):
            return 0.0
        if left.get("title") and right.get("title") and left.get("title") == right.get("title"):
            return 1.0
        left_entities = set(left.get("entities") or [])
        right_entities = set(right.get("entities") or [])
        if left_entities and right_entities and left_entities.intersection(right_entities):
            return 0.95
        left_tokens = set(left.get("tokens") or [])
        right_tokens = set(right.get("tokens") or [])
        if not left_tokens or not right_tokens:
            return 0.0
        return float(
            len(left_tokens.intersection(right_tokens))
            / max(1, min(len(left_tokens), len(right_tokens)))
        )

    def _post_find_recent_topic_matches(self, *, text_value: str, tid: int):
        engine = self._memory_get_external_engine()
        if engine is None:
            return self._post_find_recent_topic_matches_legacy(text_value=text_value, tid=tid)
        return engine.post_find_recent_topic_matches(text_value=text_value, round_id=_pid(tid))

    def _post_find_recent_topic_matches_legacy(self, *, text_value: str, tid: int):
        matches = []
        fingerprint = self._post_topic_fingerprint(text_value)
        recent_roots = self._memory_get_recent_root_posts(
            tid=_pid(tid),
            limit=30,
            rounds_back=12,
        )
        for row in recent_roots:
            if self._post_root_origin_kind(row) != "text_post":
                continue
            recent_fp = self._post_topic_fingerprint(row.get("tweet") or "")
            score = self._post_topic_overlap_score(fingerprint, recent_fp)
            if score < 0.58:
                continue
            matches.append(
                {
                    "post_id": row.get("id"),
                    "round": row.get("round"),
                    "score": round(score, 3),
                    "title": recent_fp.get("title") or "",
                }
            )
        matches = sorted(
            matches,
            key=lambda item: (-float(item.get("score") or 0.0), -int(item.get("round") or 0)),
        )
        return fingerprint, matches[:3]

    def _decision_compact_text(self, value, max_chars: int = 180) -> str:
        """Normalize and truncate text fields for structured decision logs."""
        if value is None:
            return ""
        try:
            txt = str(value)
        except Exception:
            txt = ""
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) <= max_chars:
            return txt
        return txt[: max_chars - 3].rstrip() + "..."

    def _memory_normalize_toxicity_label(self):
        val = getattr(self, "toxicity", None)
        try:
            s = str(val or "").strip().lower()
        except Exception:
            s = ""
        s = re.sub(r"\s+", " ", s)
        return s

    def _memory_is_low_toxicity_profile(self):
        label = self._memory_normalize_toxicity_label()
        return label in {"no", "absolutely no"}

    def _memory_reply_references_recalled_item(self, reply_text: str, recalled_items):
        engine = self._memory_get_external_engine()
        if engine is None or not hasattr(engine, "reply_references_recalled_item"):
            return self._memory_reply_references_recalled_item_legacy(reply_text, recalled_items)
        return engine.reply_references_recalled_item(reply_text, recalled_items)

    def _memory_reply_references_recalled_item_legacy(self, reply_text: str, recalled_items):
        if not isinstance(reply_text, str) or not reply_text.strip():
            return False, "empty_reply"
        if not isinstance(recalled_items, list) or not recalled_items:
            return False, "no_recalled_items"

        norm_reply = re.sub(r"\s+", " ", reply_text).strip().lower()
        for marker in _HIGH_AFFECT_CALLBACK_MARKERS:
            if marker in norm_reply:
                return True, "callback_marker"

        reply_tokens = {
            tok
            for tok in re.findall(r"[a-z0-9']+", norm_reply)
            if len(tok) >= 4 and tok not in _MEMORY_CALLBACK_STOPWORDS
        }
        if not reply_tokens:
            return False, "no_reply_tokens"

        for item in recalled_items:
            if not isinstance(item, dict):
                continue
            mem_text = str(item.get("text") or "").strip().lower()
            if not mem_text:
                continue
            mem_tokens = {
                tok
                for tok in re.findall(r"[a-z0-9']+", mem_text)
                if len(tok) >= 4 and tok not in _MEMORY_CALLBACK_STOPWORDS
            }
            if len(mem_tokens) < 2:
                continue
            overlap = reply_tokens.intersection(mem_tokens)
            if len(overlap) >= 2:
                return True, "keyword_overlap"

        return False, "missing_callback"

    def _summarize_agent_for_follow_back(self, other_agent) -> str:
        if other_agent is None:
            return ""
        parts = [
            f"username={getattr(other_agent, 'name', '')}",
            f"age={getattr(other_agent, 'age', '')}",
            f"leaning={getattr(other_agent, 'leaning', '')}",
            f"language={getattr(other_agent, 'language', '')}",
            f"education={getattr(other_agent, 'education_level', '')}",
            f"profession={getattr(other_agent, 'profession', '')}",
            f"toxicity={getattr(other_agent, 'toxicity', '')}",
        ]
        interests = getattr(other_agent, "interests", None)
        if interests:
            if isinstance(interests, (list, tuple)):
                parts.append(
                    "interests="
                    + ", ".join(str(item) for item in interests[:5] if str(item).strip())
                )
            else:
                parts.append(f"interests={interests}")
        custom_features = getattr(other_agent, "custom_features", None) or {}
        if isinstance(custom_features, dict) and custom_features:
            parts.append(
                "custom_features="
                + ", ".join(
                    f"{key}:{value}"
                    for key, value in list(custom_features.items())[:5]
                    if str(key).strip()
                )
            )
        return "\n".join(part for part in parts if part and not part.endswith("="))

    def _should_reciprocate_follow_event(self, source_agent, action: str) -> bool:
        if self.probability_of_follow_back <= 0:
            return False
        if np.random.rand() > self.probability_of_follow_back:
            return False

        action = str(action or "").strip().lower()
        requested = "follow them back" if action == "follow" else "unfollow them back"
        source_summary = self._summarize_agent_for_follow_back(source_agent)

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["agent_roleplay_simple"]),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name="Handler",
            llm_config=self.llm_config,
            system_message=self.__effify(self.prompts["handler_instructions_simple"]),
            max_consecutive_auto_reply=0,
        )

        u2.initiate_chat(
            u1,
            message=(
                prompt_store.prompt(
                    "base_agent__should_reciprocate_follow_event__1",
                    v1="followed" if action == "follow" else "unfollowed",
                    source_summary=source_summary,
                    requested=requested,
                )
            ),
            silent=True,
            max_turns=1,
        )

        text = str(u1.chat_messages[u2][-1]["content"] or "").replace("!", "")
        u1.reset()
        u2.reset()

        return "YES" in set(re.findall(r"[A-Z]+", text.upper()))
