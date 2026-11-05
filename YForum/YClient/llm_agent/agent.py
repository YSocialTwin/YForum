"""The language-model agent of the client: ``ClientAgent`` plus the methods of the reference ``Agent``, copied verbatim.

``reference_methods.Agent`` holds what the reference agent does with a model (text cleaning, length limits,
anti-repetition, structured posts, reply-quality filters, comment styles, thread browsing and the call sites
``select_action``, ``post``, ``comment``, ``reply``, ``reaction`` ...). This class gives those methods what they read from
``self`` (the configuration attributes, with the reference's defaults and clamps) and the few things the reference gets
from elsewhere:

* the profile (``name``, ``age``, ``leaning`` ...) is the ``AgentProfile`` of the client;
* ``read``/``search``/``read_mentions``/``search_follow`` ask the recommenders of the agent through the server link;
* the calls to the server go through ``http_shim`` (reads answered by the link, writes collected as actions);
* opinion dynamics and stress/reward (F8) are the reference methods, copied; both are off unless the configuration turns
  them on. The memory engine, the proactive affect, the decision log and federation are **not** part of this phase: their
  switches are off and the hooks the copied methods call are no-ops (listed in ``docs/parity/llm-calls.md``).
"""

import copy
import json
import logging
import random
from typing import Any, Dict, Optional

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import ActionDTO, AgentProfile
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent.reference_methods import (
    DEFAULT_MAX_THREAD_CONTEXT_CHARS,
)
from YForum.YClient.llm_agent.reference_methods import Agent as ReferenceMethods
from YForum.YClient.recsys import AgentRecsys

DEFAULT_MAX_TOKENS = 768  # DEFAULT_OLLAMA_MAX_TOKENS of the reference
DEFAULT_SUBREDDIT_VIBE = (
    "casual fun subreddit about pop culture/gaming; short replies; "
    "avoid real-world politics/history detours"
)
# the agent of the reference reads these from ``config["agents"]`` with the defaults shown (``_init_*_config``)
THREAD_BROWSE = {
    # name: (default, minimum accepted (exclusive 0 -> default), maximum)
    "thread_browse_max_nodes": (400, 2000),
    "thread_browse_chunk_size": (20, 200),
    "thread_browse_top_k": (6, 20),
    "thread_browse_max_llm_steps": (3, 10),
    "thread_browse_snippet_chars": (220, 800),
    "thread_browse_context_window": (30, 200),
}
# parts of the reference that need services YForum does not have in this phase; asking for them is an error
UNSUPPORTED_ON = (
    "memory_enabled",
    "proactive_affect_enabled",
    "decision_logging_enabled",
)


def _to_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_bool(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _to_str(value, default):
    text = str(value).strip() if value is not None else ""
    return text or default


def normalize_output_tokens(raw_value) -> int:
    parsed = _to_int(raw_value, DEFAULT_MAX_TOKENS)
    return parsed if parsed > 0 else DEFAULT_MAX_TOKENS


class _ReciprocalBridge:
    """``simulation_client`` of the reference: the answer of a followed agent becomes actions of the batch."""

    def process_reciprocal_follow_event(self, actor_agent, target_user_id, action, tid=None):
        binding = http_shim.current()
        if binding.reciprocal is None:
            return
        for reply in binding.reciprocal(actor_agent, str(target_user_id), action):
            kind = "UNFOLLOW" if reply["action"] == "unfollow" else "FOLLOW"
            binding.actions.append(
                ActionDTO(
                    agent_id=reply["agent"].user_id,
                    action_type=kind,
                    payload={"target": reply["target"]},
                )
            )


class LLMClientAgent(ClientAgent, ReferenceMethods):
    """A simulated user whose decisions and texts come from a language model."""

    is_llm = True
    base_url = "yforum://server"  # the reference formats ``f"{base_url}/<route>"``; ``http_shim`` keeps the route
    # switches of the parts the reference has and this phase does not
    memory_enabled = False
    memory_high_affect_enabled = False
    memory_nuance_enabled = False
    memory_relationship_priority_enabled = (
        False  # the relationship signals come from the memory engine
    )
    proactive_affect_enabled = False
    stress_reward_enabled = False
    opinions_enabled = False
    topics_opinions = ""
    replying_to = ""

    def __init__(
        self,
        profile: AgentProfile,
        recsys: Optional[AgentRecsys],
        config: Dict[str, Any],
        prompts: Dict[str, str],
    ):
        ClientAgent.__init__(self, profile, recsys)
        agents_cfg = config.get("agents", {}) or {}
        sim_cfg = config.get("simulation", {}) or {}
        servers = config.get("servers", {}) or {}
        self.configure(agents_cfg)
        for key in UNSUPPORTED_ON:
            if _to_bool(agents_cfg.get(key, sim_cfg.get(key)), False):
                raise ValueError(
                    f"{key}: this part of the reference agent is not in YForum yet (see docs/parity/llm-calls.md)"
                )
        self.emotions = list((config.get("posts", {}) or {}).get("emotions") or [])
        self.actions_likelihood = sim_cfg.get("actions_likelihood", {})
        self.emotion_annotation_enabled = bool(sim_cfg.get("emotion_annotation", True))
        self.subreddit_vibe = (
            sim_cfg.get("subreddit_vibe") or ""
        ).strip() or DEFAULT_SUBREDDIT_VIBE
        self.max_thread_context_chars = _to_int(
            agents_cfg.get("max_thread_context_chars", DEFAULT_MAX_THREAD_CONTEXT_CHARS),
            DEFAULT_MAX_THREAD_CONTEXT_CHARS,
        )
        self.custom_features = {}
        # opinion dynamics and stress/reward (F8): as the constructor of the reference agent sets them up
        self.stubborn_topics = self._normalize_stubborn_topics(
            getattr(profile, "stubborn_topics", None)
        )
        self.opinions = getattr(profile, "opinions", None)
        self.opinion_dynamics = sim_cfg.get("opinion_dynamics", {}) or {}
        self.opinions_enabled = bool(self.opinion_dynamics.get("enabled", False))
        self._opinions_seeded = not self.opinions_enabled or bool(profile.is_page)
        self._init_stress_reward_config(config)
        # model and sampling parameters
        seed_source = random.Random(f"{config.get('seed', 0)}|{profile.name}|llm_seed")
        self.llm_config = {
            "cache_seed": None,
            "config_list": [
                {
                    "model": f"{profile.user_type}",
                    "base_url": servers.get("llm", "http://127.0.0.1:11434/v1"),
                    "timeout": 10000,
                    "api_type": "open_ai",
                    "api_key": servers.get("llm_api_key") or "NULL",
                    "price": [0, 0],
                }
            ],
            "seed": seed_source.randrange(0, 100000),
            "max_tokens": normalize_output_tokens(servers.get("llm_max_tokens")),
            "temperature": float(servers.get("llm_temperature", 0.6)),
        }
        self.llm_v_config = {
            "url": servers.get("llm_v", ""),
            "api_key": servers.get("llm_v_api_key") or "NULL",
            "temperature": servers.get("llm_v_temperature", 0.5),
            "max_tokens": _to_int(servers.get("llm_v_max_tokens"), 300),
            "model": (agents_cfg.get("llm_v_agent") or ["minicpm-v"])[0] or "minicpm-v",
        }
        self._base_temperature = float(servers.get("llm_temperature", 0.6))
        self._temperature_step = 0.05
        self._temperature_cap = 1.5
        # per-round state
        self.posts_this_round = 0
        self.writing_actions_this_round = 0
        self.replies_this_round = 0
        self._proactive_affect_this_round = 0
        self._recent_posts = []
        self._recent_comments_by_round_parent = {}
        self._recent_generated_comments = []
        # mention handling
        self.max_replies_per_round = _to_int(agents_cfg.get("max_replies_per_round"), 2)
        self.reply_cooldown_rounds = _to_int(agents_cfg.get("reply_cooldown_rounds"), 2)
        self.max_reply_chain_depth = _to_int(agents_cfg.get("max_reply_chain_depth"), 5)
        self.max_absolute_reply_depth = _to_int(agents_cfg.get("max_absolute_reply_depth"), 5)
        self.max_comments_per_thread = _to_int(agents_cfg.get("max_comments_per_thread"), 0)
        self.mention_decision_mode = agents_cfg.get("mention_decision_mode", "llm")
        self.last_replied_to = {}
        self.reply_chain_depths = {}
        # thread browsing (the reference clamps each value into 1..max, non-positive means the default)
        self.thread_browse_mode = _to_str(agents_cfg.get("thread_browse_mode"), "llm")
        self.thread_browse_order = _to_str(agents_cfg.get("thread_browse_order"), "tree_dfs")
        for name, (default, maximum) in THREAD_BROWSE.items():
            value = _to_int(agents_cfg.get(name), default)
            setattr(self, name, default if value <= 0 else min(value, maximum))
        # text rules
        self.memory_prompt_mode = _to_str(agents_cfg.get("memory_prompt_mode"), "legacy").lower()
        if self.memory_prompt_mode not in {"legacy", "subtle_forum"}:
            self.memory_prompt_mode = "legacy"
        self.forum_post_structure_strict = _to_bool(
            agents_cfg.get("forum_post_structure_strict"), False
        )
        self.reply_length_enforcement_enabled = _to_bool(
            agents_cfg.get("reply_length_enforcement_enabled"), True
        )
        self.comment_max_chars = _to_int(agents_cfg.get("comment_max_chars"), 220)
        self.comment_max_sentences = _to_int(agents_cfg.get("comment_max_sentences"), 2)
        self.post_max_chars = _to_int(agents_cfg.get("post_max_chars"), 420)
        self.post_max_sentences = _to_int(agents_cfg.get("post_max_sentences"), 3)
        self.reply_rewrite_max_attempts = _to_int(agents_cfg.get("reply_rewrite_max_attempts"), 1)
        self.reply_trim_fallback_enabled = _to_bool(
            agents_cfg.get("reply_trim_fallback_enabled"), True
        )
        self.style_elaborate_enabled = _to_bool(agents_cfg.get("style_elaborate_enabled"), False)
        self.anti_repetition_enabled = _to_bool(agents_cfg.get("anti_repetition_enabled"), True)
        self.anti_repetition_window_comments = _to_int(
            agents_cfg.get("anti_repetition_window_comments"), 6
        )
        self.simulation_client = _ReciprocalBridge()
        self.prompts: Dict[str, str] = {}
        self.set_prompts(prompts)

    # ---- the profile ------------------------------------------------------------------------------------------

    _PROFILE_ALIASES = {"type": "user_type", "pwd": "password"}

    def __getattr__(self, item: str) -> Any:
        # only called when the normal lookup failed: the attributes the reference agent has from its profile
        if item.startswith("__") or item == "profile":
            raise AttributeError(item)
        profile = self.__dict__.get("profile")
        if profile is not None:
            key = self._PROFILE_ALIASES.get(item, item)
            if hasattr(profile, key):
                return getattr(profile, key)
        raise AttributeError(item)

    # ---- prompts ----------------------------------------------------------------------------------------------

    def set_prompts(self, prompts: Dict[str, str]) -> None:
        """The prompts of this agent (a copy: the roleplay prompts get the custom-features marker)."""
        self.prompts = copy.deepcopy(dict(prompts))
        for key in (
            "agent_roleplay",
            "agent_roleplay_simple",
            "agent_roleplay_base",
            "agent_roleplay_comments_share",
        ):
            if key in self.prompts:
                self.prompts[key] = self._augment_roleplay_prompt_with_custom_features(
                    self.prompts[key]
                )

    # ---- reading the server (the reference asks its recommenders) ---------------------------------------------

    def read(self, article=False):
        rec = self.content_rec_sys
        answer = http_shim.current().link.call("read", rec.request(self.user_id, article))
        return json.dumps(answer if isinstance(answer, list) else [])

    def search(self):
        body = self.content_rec_sys.search_request()
        body["uid"] = self.user_id
        answer = http_shim.current().link.call("search", body)
        return json.dumps(answer if isinstance(answer, list) else [])

    def read_mentions(self):
        body = self.content_rec_sys.search_request()
        body["uid"] = self.user_id
        answer = http_shim.current().link.call("read_mentions", body)
        return json.dumps(answer if answer is not None else [])

    def search_follow(self):
        answer = http_shim.current().link.call(
            "follow_suggestions", self.follow_rec_sys.request(self.user_id)
        )
        if not isinstance(answer, dict) or "status" in answer:
            return {}
        return answer

    def _post_json_api(self, route, payload):
        return http_shim.post(f"{self.base_url}/{route}", data=json.dumps(payload))

    # ---- follow back ------------------------------------------------------------------------------------------

    def handle_reciprocal_follow_event(self, source, action, round_id, link, rng):
        """The follow or unfollow this agent answers with, as ``handle_reciprocal_follow_event`` of the reference.

        The guards are the reference's (nobody follows itself; no follow back of an existing edge, no unfollow back of a
        missing one); then, with probability ``probability_of_follow_back``, the model is asked
        (``_should_reciprocate_follow_event``). The action is returned for the caller to send.
        """
        if source is None or not source.user_id or source.user_id == self.user_id:
            return []
        action = str(action or "").strip().lower()
        reverse = self.follows(link, source.user_id)
        if (action == "follow" and reverse) or (action == "unfollow" and not reverse):
            return []
        binding = http_shim.Binding(link, self, rng, round_id=round_id)
        self.seed_global_random(rng)
        with http_shim.bind(binding):
            if not self._should_reciprocate_follow_event(source, action):
                return []
        return [{"agent": self, "target": source.user_id, "action": action}]

    # ---- hooks of parts that are not in this phase (no-ops) ---------------------------------------------------

    def _decision_log(self, payload):
        return None

    def _memory_get_external_engine(self):
        return None

    def _crosspost_adapt(self, dest, text):
        return text

    def _crosspost_decider(self):
        return None

    def _memory_after_post(self, **kwargs):
        return None

    def _memory_after_comment(self, **kwargs):
        return None

    def _memory_after_vote(self, **kwargs):
        return None

    # ---- news, images and reposts: no feed and no image to offer until F8/F10 (the reference answers the same) --

    def select_link(self, tid):
        return None, None

    def select_standalone_image(self, tid):
        return None

    def select_image(self, tid):
        return None, None

    def share_link(self, tid, article, website):
        return None

    def share_image(self, tid, image_post):
        return None

    def comment_image(self, image, tid, article_id=None):
        return None

    def share(self, post_id, tid):
        return None

    # ---- the generator calls ----------------------------------------------------------------------------------

    @staticmethod
    def seed_global_random(rng: random.Random) -> None:
        """The reference draws from the global ``random`` and ``numpy.random``; a step seeds them from its own stream."""
        import numpy as np

        random.seed(rng.getrandbits(64))
        np.random.seed(rng.getrandbits(32))

    def log(self) -> logging.Logger:
        return logging.getLogger(f"YForum.llm_agent.{self.name}")
