# Provenance: copied from YClientReddit y_client/classes/base_agent.py (commit 7339e56).
# Changes: only the methods listed in tools/extract_llm_agent.py, verbatim, inside a mixin, except int(<id>) -> _pid(<id>) (ids are strings, D-1); module-level names they use
# are defined at the top; written by tools/extract_llm_agent.py, do not edit by hand.
"""Reference methods of the LLM agent (source sha256 72c434c50f2bdc921afe1392dd6a59a9dfe8fcba276cb6462c4e0fb1c826c84f). See tools/extract_llm_agent.py."""

import hashlib
import json
import random
import re

import numpy as np

from YForum import prompt_store
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum.YClient.llm.direct import AssistantAgent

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
