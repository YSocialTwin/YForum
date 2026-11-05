# Provenance: copied from YSimulator YSimulator/YClient/LLM_interactions/llm_service.py (commit 2fc1721).
# Changes: import paths YSimulator -> YForum; no functional change
import logging
import os
import random
from typing import Any, Dict, List, Optional

# Fix langchain verbose attribute error
# Set environment variable before importing langchain packages
os.environ.setdefault("LANGCHAIN_VERBOSE", "false")

import ray
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama

from YForum import prompt_store, protocol_tokens

# Initialize logger
logger = logging.getLogger(__name__)

# Constants
DEFAULT_FALLBACK_REACTION = "LIKE"

# Default prompt templates for image description
DEFAULT_IMAGE_DESCRIPTION_PROMPTS = {
    "system_template": prompt_store.get("llm_service__module__1"),
    "user_template": prompt_store.get("llm_service__module__2"),
}


def _append_custom_features_to_persona(persona: str, agent_attrs: Optional[Dict[str, Any]]) -> str:
    custom_features = dict((agent_attrs or {}).get("custom_features") or {})
    if not custom_features:
        return persona

    parts = []
    for key in sorted(custom_features.keys(), key=lambda value: str(value).lower()):
        label = str(key).strip()
        if not label:
            continue
        raw_value = custom_features.get(key)
        value = str(raw_value).strip() if raw_value is not None else ""
        parts.append(f"{label}: {value}" if value else label)

    if not parts:
        return persona

    return f"{persona.rstrip()} " + prompt_store.prompt(
        "custom_features_persona", details="; ".join(parts)
    )


def _stress_prompt_block(agent_attrs: Optional[Dict[str, Any]]) -> str:
    attrs = agent_attrs or {}
    label = str(attrs.get("stress_level_label") or "").strip()
    scale = attrs.get("stress_level_scale")
    if not label or scale is None:
        return ""
    return prompt_store.prompt(
        "llm_service__stress_prompt_block__1",
        label=label,
        scale=scale,
    )


# Use standard Ray actor (CPU) - the GPU is managed by Ollama internally
@ray.remote
class LLMService:
    def __init__(
        self,
        llm_config: Optional[Dict[str, Any]] = None,
        prompts_config: Optional[Dict[str, Any]] = None,
        llm_v_config: Optional[Dict[str, Any]] = None,
        logging_config: Optional[Dict[str, Any]] = None,
    ):
        # Load configuration with defaults
        if llm_config is None:
            llm_config = {
                "address": "localhost",
                "port": 11434,
                "model": "llama3.2",
                "temperature": 0.7,
            }

        if prompts_config is None:
            print("⚠ Warning: No prompts configuration provided. Using default fallback prompts.")
            prompts_config = {
                "personas": {
                    "0": "You are a 'Validator'. Skeptical, brief, authentic.",
                    "1": prompt_store.get("llm_service__init____1"),
                    "2": "You are an 'Explorer'. Curious, asking questions.",
                },
                "generate_post": {
                    "system_template": "{persona}",
                    "user_template": prompt_store.get("llm_service__init____2"),
                },
                "decide_reaction": {
                    "system_template": prompt_store.get("llm_service__init____3"),
                    "user_template": "{post_content}",
                },
                "generate_comment": {
                    "system_template": prompt_store.get("llm_service__init____4"),
                    "user_template": prompt_store.get("llm_service__init____5"),
                },
                "generate_read_reaction": {
                    "system_template": "{persona} You're deciding how to react to content you discovered.",
                    "user_template": prompt_store.get("llm_service__init____6"),
                },
                "decide_search_action": {
                    "system_template": prompt_store.get("llm_service__init____7"),
                    "user_template": prompt_store.get("llm_service__init____8"),
                },
                "generate_share_commentary": {
                    "system_template": prompt_store.get("llm_service__init____9"),
                    "user_template": prompt_store.get("llm_service__init____10"),
                },
            }

        # Store prompts configuration
        self.prompts_config = prompts_config

        # Build base_url from address and port, tolerating missing config values.
        llm_address = str((llm_config or {}).get("address") or "localhost").strip()
        llm_port = (llm_config or {}).get("port", 11434)
        llm_model = str((llm_config or {}).get("model") or "llama3.2")
        llm_temperature = (llm_config or {}).get("temperature", 0.7)

        if llm_address.startswith("http://") or llm_address.startswith("https://"):
            logger.warning(
                f"LLM config address should not include protocol (http://). Removing it from {llm_address}"
            )
            llm_address = llm_address.replace("http://", "").replace("https://", "")
        if ":" in llm_address:
            logger.warning(f"LLM config address include port.")
            base_url = f"http://{llm_address}".replace("/v1", "")
        else:
            base_url = f"http://{llm_address}:{llm_port}".replace("/v1", "")

        llm_config = dict(llm_config or {})
        llm_config["address"] = llm_address
        llm_config["port"] = llm_port
        llm_config["model"] = llm_model
        llm_config["temperature"] = llm_temperature

        # Initialize LLM with configuration
        self.llm = ChatOllama(model=llm_model, temperature=llm_temperature, base_url=base_url)

        # Initialize vision LLM if config provided
        self.llm_v = None
        if llm_v_config:
            llm_v_config = dict(llm_v_config or {})
            llm_v_address = str(llm_v_config.get("address") or "localhost").strip()
            llm_v_port = llm_v_config.get("port", 11434)
            llm_v_model = str(llm_v_config.get("model") or "llama3.2")
            llm_v_temperature = llm_v_config.get("temperature", 0.5)

            if llm_v_address.startswith("http://") or llm_v_address.startswith("https://"):
                logger.warning(
                    f"LLM config address should not include protocol (http://). Removing it from {llm_v_address}"
                )
                llm_v_address = llm_v_address.replace("http://", "").replace("https://", "")
            if ":" in llm_v_address:
                logger.warning(f"LLM config address include port.")
                base_url_v = f"http://{llm_v_address}".replace("/v1", "")
            else:
                base_url_v = f"http://{llm_v_address}:{llm_v_port}".replace("/v1", "")

            self.llm_v = ChatOllama(
                model=llm_v_model,
                temperature=llm_v_temperature,
                base_url=base_url_v,
            )

        # Set up prompt logging if enabled
        if logging_config is None:
            logging_config = {}

        enable_prompt_log = logging_config.get("enable_prompt_log", False)
        self.prompt_logger = None

        if enable_prompt_log:
            # Set up prompt logger with file handler
            import os
            from logging.handlers import RotatingFileHandler
            from pathlib import Path

            # Get log directory from logging_config or use default
            log_dir = logging_config.get("log_dir", "./logs")
            log_dir = Path(log_dir)
            log_dir.mkdir(exist_ok=True)

            # Create prompt logger
            self.prompt_logger = logging.getLogger(f"{logger.name}.prompts")
            self.prompt_logger.setLevel(logging.DEBUG)
            self.prompt_logger.propagate = False

            # Only add handler if it doesn't exist
            if not self.prompt_logger.handlers:
                prompt_log_file = log_dir / "llm_prompts.log"

                # Create rotating file handler
                prompt_handler = RotatingFileHandler(
                    prompt_log_file, maxBytes=50 * 1024 * 1024, backupCount=3
                )
                prompt_handler.setLevel(logging.DEBUG)

                # Create formatter
                import json
                from datetime import datetime

                class PromptJsonFormatter(logging.Formatter):
                    def format(self, record):
                        log_data = {
                            "timestamp": datetime.utcnow().isoformat(),
                            "level": record.levelname,
                            "message": record.getMessage(),
                        }
                        if hasattr(record, "extra_data"):
                            log_data.update(record.extra_data)
                        return json.dumps(log_data, indent=2)

                prompt_handler.setFormatter(PromptJsonFormatter())
                self.prompt_logger.addHandler(prompt_handler)
                logger.info("Prompt logging enabled in LLM service")

        # Configure main logger to write to file
        self._setup_logger(logging_config)

    def _setup_logger(self, logging_config: Optional[Dict[str, Any]] = None):
        """
        Configure the module-level logger to write to {client_id}_actor.log file.

        This ensures all error messages, warnings, and info logs from LLMService
        are saved to files instead of only appearing on stdout/stderr.

        Args:
            logging_config: Dictionary with:
                - log_dir: Directory for log files (default: "./logs")
                - client_id: Client identifier for log filename (default: "llm")
                - enable_actor_log: Whether to enable file logging (default: True)
        """
        if logging_config is None:
            logging_config = {}

        # Check if file logging is enabled
        enable_actor_log = logging_config.get("enable_actor_log", True)
        if not enable_actor_log:
            return

        # Get configuration
        from pathlib import Path

        log_dir = Path(logging_config.get("log_dir", "./logs"))
        client_id = logging_config.get("client_id", "llm")

        # Create log directory
        log_dir.mkdir(parents=True, exist_ok=True)

        # Configure logger
        logger.setLevel(logging.INFO)

        # Remove existing handlers to avoid duplicates
        logger.handlers = []

        # Create file handler with rotation
        from logging.handlers import RotatingFileHandler

        log_file = log_dir / f"{client_id}_actor.log"
        handler = RotatingFileHandler(log_file, maxBytes=10 * 1024 * 1024, backupCount=5)  # 10MB

        # Create JSON formatter matching client.py pattern
        import json
        from datetime import datetime

        class JsonFormatter(logging.Formatter):
            def format(self, record: logging.LogRecord) -> str:
                log_data = {
                    "timestamp": datetime.utcnow().isoformat(),
                    "level": record.levelname,
                    "message": record.getMessage(),
                    "module": record.module,
                    "function": record.funcName,
                    "line": record.lineno,
                }
                if hasattr(record, "execution_time"):
                    log_data["execution_time_ms"] = record.execution_time
                if hasattr(record, "extra_data"):
                    log_data.update(record.extra_data)
                return json.dumps(log_data)

        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

        logger.info(f"LLMService logger configured to write to {log_file}")

    def _log_prompt(
        self, method_name: str, system_msg: str, user_msg: str, agent_attrs: dict = None
    ):
        """
        Log the prompt details for debugging.

        Args:
            method_name: Name of the method generating the prompt
            system_msg: System message content
            user_msg: User message content
            agent_attrs: Optional agent attributes used in prompt generation
        """
        if self.prompt_logger is not None:
            log_data = {
                "method": method_name,
                "system_message": system_msg,
                "user_message": user_msg,
            }
            if agent_attrs:
                log_data["agent_attrs"] = {
                    k: v
                    for k, v in agent_attrs.items()
                    if k
                    in [
                        "name",
                        "topic",
                        "topic_opinion",
                        "topic_opinion_value",
                        "post_topics",
                        "post_opinions",
                        "cluster_id",
                    ]
                }
            self.prompt_logger.debug(f"LLM Prompt - {method_name}", extra={"extra_data": log_data})

    def _build_persona(self, cluster_id: int, agent_attrs: dict = None) -> str:
        """
        Build a persona string for an agent using either attributes or fallback.

        Args:
            cluster_id: Cluster/persona ID for fallback
            agent_attrs: Dict with agent attributes (name, age, gender, nationality,
                        profession, political_leaning, oe, co, ex, ag, ne, toxicity)

        Returns:
            str: Formatted persona string
        """
        # If agent attributes are provided, use the persona template
        agent_attrs = prompt_store.localize_attrs(
            agent_attrs
        )  # profile values in the prompt language
        if agent_attrs and self.prompts_config.get("persona_template"):
            template = self.prompts_config["persona_template"]
            try:
                # Build persona from template with agent attributes
                persona = template.format(
                    name=agent_attrs.get("name", "Anonymous"),
                    age=agent_attrs.get("age", "unknown"),
                    gender=agent_attrs.get("gender", "person"),
                    nationality=agent_attrs.get("nationality", "citizen"),
                    profession=agent_attrs.get("profession", "individual"),
                    political_leaning=agent_attrs.get("political_leaning", "neutral"),
                    oe=agent_attrs.get("oe", "average in openness"),
                    co=agent_attrs.get("co", "average in conscientiousness"),
                    ex=agent_attrs.get("ex", "average in extraversion"),
                    ag=agent_attrs.get("ag", "average in agreeableness"),
                    ne=agent_attrs.get("ne", "average in neuroticism"),
                )
                return _append_custom_features_to_persona(persona, agent_attrs)
            except KeyError:
                # If template formatting fails, fall back to cluster-based persona
                pass

        # Fallback to cluster-based persona
        persona = self.prompts_config["personas"].get(
            str(cluster_id), "You are a social media user."
        )
        return _append_custom_features_to_persona(persona, agent_attrs)

    def _memory_blocks(self, agent_attrs: Optional[dict]) -> Dict[str, str]:
        attrs = agent_attrs or {}
        return {
            "post_style": str(attrs.get("memory_post_style_text") or "").strip(),
            "reply_context": str(attrs.get("memory_reply_context_text") or "").strip(),
            "reply_cues": str(attrs.get("memory_reply_cues_text") or "").strip(),
            "browse_context": str(attrs.get("memory_browse_context_text") or "").strip(),
        }

    def _system_messages_block(self, agent_attrs: Optional[dict]) -> str:
        messages = (agent_attrs or {}).get("system_messages") or []
        if not isinstance(messages, list) or not messages:
            return ""

        lines = ["Active system messages addressed to you for this round."]
        lines.append(prompt_store.get("llm_service__system_messages_block__1"))
        for item in messages:
            if not isinstance(item, dict):
                continue
            message_text = str(item.get("message") or "").strip()
            if not message_text:
                continue
            message_type = str(item.get("type") or "system").strip() or "system"
            lines.append(f"- [{message_type}] {message_text}")
        return "\n".join(lines) if len(lines) > 2 else ""

    def generate_post(self, cluster_id: int, day: int, slot: int, agent_attrs: dict = None) -> str:
        """Generate content based on Persona."""
        # Build persona using attributes or fallback
        persona = self._build_persona(cluster_id, agent_attrs)

        # Get toxicity level (default to "no" if not provided)
        toxicity = agent_attrs.get("toxicity", "no") if agent_attrs else "no"

        # Get topic if available
        topic = agent_attrs.get("topic") if agent_attrs else None
        memory_blocks = self._memory_blocks(agent_attrs)
        system_messages_block = self._system_messages_block(agent_attrs)
        stress_block = _stress_prompt_block(agent_attrs)

        # DEBUG: Log if topic is unexpectedly missing
        # Note: null topic is EXPECTED when agent has no interests (per INTERESTS.md)
        if not topic and agent_attrs and "topic" in agent_attrs:
            agent_name = agent_attrs.get("name", "Unknown")
            logger.warning(
                f"Topic is explicitly None for agent {agent_name} in generate_post. "
                f"This may indicate the agent has no interests defined or interests are malformed."
            )

        # Get opinion on the topic if available
        topic_opinion = agent_attrs.get("topic_opinion") if agent_attrs else None

        # Get prompt templates from configuration
        system_template = self.prompts_config["generate_post"]["system_template"]
        user_template = self.prompts_config["generate_post"]["user_template"]

        # Format templates
        system_msg = (
            system_template.format(persona=persona, toxicity=toxicity) if system_template else ""
        )

        # Build topic instruction with opinion if available
        if topic and topic_opinion:
            topic_instruction = prompt_store.prompt(
                "llm_service__generate_post__1",
                topic=topic,
                topic_opinion=topic_opinion,
            )
        elif topic:
            topic_instruction = f" You MUST write about the topic: {topic}."
        else:
            topic_instruction = ""
        if memory_blocks["post_style"]:
            topic_instruction += prompt_store.prompt(
                "llm_service__generate_post__2",
                post_style=memory_blocks["post_style"],
            )

        # Format user message with all placeholders
        user_msg = user_template.format(
            persona=persona,
            toxicity=toxicity,
            day=day,
            slot=slot,
            topic_instruction=topic_instruction,
        )
        if system_messages_block:
            user_msg += f"\n\n{system_messages_block}"
        if stress_block:
            user_msg += f"\n\n{stress_block}"

        # Log the prompt for debugging
        self._log_prompt("generate_post", system_msg, user_msg, agent_attrs)

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])
        chain = prompt | self.llm | StrOutputParser()

        try:
            return chain.invoke({})
        except Exception as e:
            logger.error(f"Ollama error in generate_post: {type(e).__name__}: {str(e)}")
            logger.error(f"Cluster: {cluster_id}, Day: {day}, Slot: {slot}, Topic: {topic}")
            # Log additional context
            import traceback

            logger.debug(f"Full traceback:\n{traceback.format_exc()}")
            # Return fallback content
            fallback = f"Post for day {day}, slot {slot}"
            if topic:
                fallback = f"Thoughts on {topic}"
            logger.warning(f"Returning fallback content: {fallback}")
            return fallback

    def decide_reaction(self, cluster_id: int, post_content: str) -> str:
        """Decide: LIKE, COMMENT, or IGNORE."""
        # Build persona from cluster_id
        persona = self._build_persona(cluster_id, None)

        # Get prompt templates from configuration
        system_template = self.prompts_config["decide_reaction"]["system_template"]
        user_template = self.prompts_config["decide_reaction"]["user_template"]

        # Format templates
        system_msg = (
            system_template.format(cluster_id=cluster_id, persona=persona)
            if system_template
            else ""
        )
        user_msg = user_template.format(
            cluster_id=cluster_id, persona=persona, post_content=post_content
        )

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])
        chain = prompt | self.llm | StrOutputParser()

        try:
            result = chain.invoke({}).strip().upper()

            if protocol_tokens.has_token(result, protocol_tokens.LIKE):
                return "LIKE"
            if protocol_tokens.has_token(result, protocol_tokens.COMMENT):
                return "COMMENT"
            return "IGNORE"
        except Exception as e:
            logger.error(f"Ollama error in decide_reaction: {type(e).__name__}: {str(e)}")
            logger.error(f"Cluster: {cluster_id}, Post content length: {len(post_content)}")
            # Log additional context
            import traceback

            logger.debug(f"Full traceback:\n{traceback.format_exc()}")
            logger.warning("Returning fallback reaction: IGNORE")
            return "IGNORE"

    def generate_news_commentary(self, article: dict, website_name: str = None) -> str:
        """
        Generate engaging social media commentary for a news article.

        Args:
            article: Article dictionary with 'title' and 'summary' keys
            website_name: Name of the website/page sharing the article

        Returns:
            str: Generated commentary (max 280 characters)
        """
        # Extract article information
        article_title = article.get("title", "News Article")
        article_text = article.get("summary", article.get("description", ""))

        # Default website name if not provided
        if not website_name:
            website_name = "this website"

        # Get prompt templates from configuration
        system_template = self.prompts_config["generate_news_commentary"]["system_template"]
        user_template = self.prompts_config["generate_news_commentary"]["user_template"]

        # Format templates
        system_msg = system_template.format(website_name=website_name)
        user_msg = user_template.format(article_title=article_title, article_text=article_text)

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        # Get commentary from LLM
        try:
            chain = prompt | self.llm | StrOutputParser()
            commentary = chain.invoke({}).strip()

            return commentary
        except Exception:
            # Fallback if LLM fails
            return f"Check out this article: {article_title}"

    def generate_comment(
        self,
        cluster_id: int,
        post_content: str,
        agent_attrs: dict = None,
        author_name: str = "Someone",
        thread_context: list = None,
    ) -> str:
        """
        Generate a comment on a post to continue the discussion.

        This method is called remotely via Ray actor (e.g., self.llm.generate_comment.remote(...)).

        Args:
            cluster_id: Cluster/persona ID of the agent
            post_content: Content of the post to comment on
            agent_attrs: Dict with agent attributes for dynamic persona building
            author_name: Username of the post author
            thread_context: List of dicts with thread context (preceding posts/comments in chronological order)
                           Each dict has keys: username, tweet

        Returns:
            str: Generated comment text
        """
        # Build persona using attributes or fallback
        persona = self._build_persona(cluster_id, agent_attrs)

        # Get toxicity level (default to "no" if not provided)
        toxicity = agent_attrs.get("toxicity", "no") if agent_attrs else "no"
        memory_blocks = self._memory_blocks(agent_attrs)
        system_messages_block = self._system_messages_block(agent_attrs)
        stress_block = _stress_prompt_block(agent_attrs)

        # Get opinions on the post's topics if available
        opinion_instruction = ""
        if agent_attrs and "post_topics" in agent_attrs and agent_attrs["post_topics"]:
            topics = agent_attrs["post_topics"]
            opinions = agent_attrs.get("post_opinions", {})

            if topics and opinions:
                opinion_parts = []
                for topic in topics:
                    if topic in opinions:
                        opinion_parts.append(f"{topic}: {opinions[topic]}")

                if opinion_parts:
                    opinion_str = ", ".join(opinion_parts)
                    opinion_instruction = f" Your opinions on the discussed topics: {opinion_str}. Express your viewpoint accordingly."

        # Get prompt templates from configuration
        system_template = self.prompts_config["generate_comment"]["system_template"]
        user_template = self.prompts_config["generate_comment"]["user_template"]

        # Format thread context if provided
        thread_context_str = ""
        thread_context_instruction = ""
        if thread_context and len(thread_context) > 0:
            thread_context_lines = []
            for ctx in thread_context:
                username = ctx.get("username", "Someone")
                tweet = ctx.get("tweet", "")
                thread_context_lines.append(f"{username}: {tweet}")
            thread_context_str = "\n".join(thread_context_lines)
            thread_context_instruction = prompt_store.prompt(
                "llm_service__generate_comment__1",
                thread_context_str=thread_context_str,
                author_name=author_name,
            )

        # Format templates
        system_msg = (
            system_template.format(persona=persona, toxicity=toxicity) if system_template else ""
        )
        user_msg = user_template.format(
            persona=persona,
            toxicity=toxicity,
            author_name=author_name,
            post_content=post_content,
            thread_context_instruction=thread_context_instruction,
        )

        # Add opinion instruction if available
        if opinion_instruction:
            user_msg += opinion_instruction
        if system_messages_block:
            user_msg += f"\n\n{system_messages_block}"
        if stress_block:
            user_msg += f"\n\n{stress_block}"
        if memory_blocks["reply_context"]:
            user_msg += f"\n\nMemory context:\n{memory_blocks['reply_context']}"
        if memory_blocks["reply_cues"]:
            user_msg += prompt_store.prompt(
                "llm_service__generate_comment__2",
                reply_cues=memory_blocks["reply_cues"],
            )

        # Log the prompt for debugging
        self._log_prompt("generate_comment", system_msg, user_msg, agent_attrs)

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            chain = prompt | self.llm | StrOutputParser()
            comment = chain.invoke({}).strip()

            return comment
        except Exception:
            # Fallback if LLM fails
            return "Interesting perspective!"

    def generate_share_commentary(
        self,
        cluster_id: int,
        post_content: str,
        agent_attrs: dict = None,
        author_name: str = "Someone",
    ) -> str:
        """
        Generate commentary for sharing/resharing a post.

        This method is called remotely via Ray actor for LLM-based share actions.
        Unlike rule-based sharing (simple reshare), this generates personalized
        commentary explaining why the agent is sharing the post.

        Args:
            cluster_id: Cluster/persona ID of the agent
            post_content: Content of the post being reshared
            agent_attrs: Dict with agent attributes (name, opinions on post topics, etc.)
            author_name: Username of the original post author

        Returns:
            str: Generated share commentary text (max 200 characters)
        """
        # Build persona using attributes or fallback
        persona = self._build_persona(cluster_id, agent_attrs)

        # Get toxicity level (default to "no" if not provided)
        toxicity = agent_attrs.get("toxicity", "no") if agent_attrs else "no"
        memory_blocks = self._memory_blocks(agent_attrs)

        # Get opinions on the post's topics if available
        opinion_instruction = ""
        if agent_attrs and "post_topics" in agent_attrs and agent_attrs["post_topics"]:
            topics = agent_attrs["post_topics"]
            opinions = agent_attrs.get("post_opinions", {})

            if topics and opinions:
                opinion_parts = []
                for topic in topics:
                    if topic in opinions:
                        opinion_parts.append(f"{topic}: {opinions[topic]}")

                if opinion_parts:
                    opinion_str = ", ".join(opinion_parts)
                    opinion_instruction = f" Your opinions on the discussed topics: {opinion_str}. Reflect your viewpoint in your commentary."

        # Get prompt templates from configuration with fallback
        if "generate_share_commentary" not in self.prompts_config:
            # Fallback if prompt not configured
            logger.warning("generate_share_commentary prompt not found in config, using fallback")
            return "Sharing this!"

        system_template = self.prompts_config["generate_share_commentary"]["system_template"]
        user_template = self.prompts_config["generate_share_commentary"]["user_template"]

        # Format templates
        system_msg = (
            system_template.format(persona=persona, toxicity=toxicity) if system_template else ""
        )
        user_msg = user_template.format(
            persona=persona,
            toxicity=toxicity,
            author_name=author_name,
            post_content=post_content,
        )

        # Add opinion instruction if available
        if opinion_instruction:
            user_msg += opinion_instruction
        if memory_blocks["reply_context"]:
            user_msg += f"\n\nMemory context:\n{memory_blocks['reply_context']}"
        if memory_blocks["reply_cues"]:
            user_msg += prompt_store.prompt(
                "llm_service__generate_comment__2",
                reply_cues=memory_blocks["reply_cues"],
            )

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            chain = prompt | self.llm | StrOutputParser()
            commentary = chain.invoke({}).strip()

            return commentary
        except Exception:
            # Fallback if LLM fails
            return "Sharing this!"

    def decide_crosspost(
        self, name: str, profile: str, trigger: str, text: str, destinations: str
    ) -> str:
        """The raw reply of the model to the cross-post decision (crosspost.decision = llm: a JSON object, read by
        federation.parse_decision). Errors propagate: the client then falls back to the Bernoulli draw.
        """
        phrase = prompt_store.get("crosspost_decide_publish")
        message = prompt_store.prompt(
            "crosspost_decide",
            name=name,
            profile=profile,
            trigger=phrase,
            text=text,
            destinations=destinations,
        )
        chain = (
            ChatPromptTemplate.from_messages([("user", "{message}")]) | self.llm | StrOutputParser()
        )
        return chain.invoke({"message": message}).strip()

    def adapt_crosspost(self, dest: str, text: str, source_platform: str = "") -> str:
        """The agent's post rewritten for another platform (cross-post as an agent action); "" when it fails."""
        try:
            message = prompt_store.prompt(
                f"crosspost_adapt_{dest}", source_platform=source_platform, text=text
            )
            chain = (
                ChatPromptTemplate.from_messages([("user", "{message}")])
                | self.llm
                | StrOutputParser()
            )
            return chain.invoke({"message": message}).strip()
        except Exception as exc:
            logger.warning(f"cross-post adaptation failed: {exc}")
            return ""

    def annotate_stress_reward_text(
        self,
        text: str,
        prompt_key: str,
        actor_user_id: str = "",
        recipient_user_id: str = "",
    ) -> str:
        """Return a JSON annotation for stress/reward scoring."""
        system_prompt = self.prompts_config.get(prompt_key)
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            logger.warning(f"{prompt_key} prompt not found in config")
            return "{}"

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", system_prompt),
                (
                    "user",
                    (
                        prompt_store.prompt(
                            "llm_service__annotate_stress_reward_text__1",
                            actor_user_id=actor_user_id,
                            recipient_user_id=recipient_user_id,
                            text=text,
                        )
                    ),
                ),
            ]
        )

        try:
            chain = prompt | self.llm | StrOutputParser()
            return chain.invoke({}).strip()
        except Exception as exc:
            logger.warning(f"stress/reward annotation failed: {exc}")
            return "{}"

    def generate_read_reaction(
        self, cluster_id: int, post_content: str, agent_attrs: dict = None
    ) -> str:
        """
        Decide how to react to a post discovered via read/recommendation.

        This method is called remotely via Ray actor for the read action.

        Args:
            cluster_id: Cluster/persona ID of the agent
            post_content: Content of the post to react to
            agent_attrs: Dict with agent attributes for dynamic persona building

        Returns:
            str: Reaction type - one of: LIKE, LOVE, LAUGH, ANGRY, SAD,
                REPORT_TOXIC, REPORT_OFFENSIVE, IGNORE
        """
        # Build persona using attributes or fallback
        persona = self._build_persona(cluster_id, agent_attrs)
        memory_blocks = self._memory_blocks(agent_attrs)

        # Get opinions on the post's topics if available
        opinion_instruction = ""
        if agent_attrs and "post_topics" in agent_attrs and agent_attrs["post_topics"]:
            topics = agent_attrs["post_topics"]
            opinions = agent_attrs.get("post_opinions", {})

            if topics and opinions:
                opinion_parts = []
                for topic in topics:
                    if topic in opinions:
                        opinion_parts.append(f"{topic}: {opinions[topic]}")

                if opinion_parts:
                    opinion_str = ", ".join(opinion_parts)
                    opinion_instruction = (
                        f" Your opinions on the discussed topics: {opinion_str}. React accordingly."
                    )

        # Get prompt templates from configuration
        system_template = self.prompts_config["generate_read_reaction"]["system_template"]
        user_template = self.prompts_config["generate_read_reaction"]["user_template"]

        # Format templates
        system_msg = system_template.format(persona=persona) if system_template else ""
        user_msg = user_template.format(persona=persona, post_content=post_content)

        # Add opinion instruction if available
        if opinion_instruction:
            user_msg += opinion_instruction
        if memory_blocks["browse_context"]:
            user_msg += f"\n\nBrowsing memory:\n{memory_blocks['browse_context']}"

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            chain = prompt | self.llm | StrOutputParser()
            result = chain.invoke({}).strip().upper()

            if protocol_tokens.has_token(result, protocol_tokens.REPORT_TOXIC) or (
                protocol_tokens.has_token(result, protocol_tokens.REPORT)
                and protocol_tokens.has_token(result, protocol_tokens.TOXIC)
            ):
                return "REPORT_TOXIC"
            if protocol_tokens.has_token(result, protocol_tokens.REPORT_OFFENSIVE) or (
                protocol_tokens.has_token(result, protocol_tokens.REPORT)
                and protocol_tokens.has_token(result, protocol_tokens.OFFENSIVE)
            ):
                return "REPORT_OFFENSIVE"
            # Parse LLM response - look for valid reactions
            if protocol_tokens.has_token(result, protocol_tokens.LOVE):
                return "LOVE"
            if protocol_tokens.has_token(result, protocol_tokens.LIKE):
                return "LIKE"
            if protocol_tokens.has_token(result, protocol_tokens.LAUGH):
                return "LAUGH"
            if protocol_tokens.has_token(
                result, protocol_tokens.ANGRY
            ) or protocol_tokens.has_token(result, protocol_tokens.DISLIKE):
                return "ANGRY"  # Map DISLIKE to ANGRY
            if protocol_tokens.has_token(result, protocol_tokens.SAD):
                return "SAD"
            if protocol_tokens.has_token(result, protocol_tokens.IGNORE):
                return "IGNORE"

            # Default to fallback reaction if unclear
            return DEFAULT_FALLBACK_REACTION
        except Exception:
            # Fallback if LLM fails
            return DEFAULT_FALLBACK_REACTION

    def generate_follow_decision(self, cluster_id: int, candidate_users: list) -> str:
        """
        Decide whether to follow one of the suggested users.

        This method is called remotely via Ray actor for the follow action.

        Args:
            cluster_id: Cluster/persona ID of the agent
            candidate_users: List of user IDs that could be followed

        Returns:
            str: User ID to follow, or None to skip following
        """
        # If no candidates, return None
        if not candidate_users:
            return None

        # Get follow probability from configuration
        follow_config = self.prompts_config.get("generate_follow_decision", {})
        follow_probability = follow_config.get("follow_probability", 0.7)

        # Simple heuristic: follow with configured probability
        if random.random() < follow_probability:
            return random.choice(candidate_users)
        else:
            return None  # Skip following this time

    def decide_search_action(
        self, cluster_id: int, post_content: str, agent_attrs: dict = None
    ) -> str:
        """
        Decide which action to perform on a searched post: comment, share, or react.

        This method is called remotely via Ray actor for the search action.
        LLM agents use this to decide how to engage with discovered content.

        Args:
            cluster_id: Cluster/persona ID of the agent
            post_content: Content of the post found via search
            agent_attrs: Dict with agent attributes for dynamic persona building

        Returns:
            str: Action type - one of: "COMMENT", "SHARE", "LIKE", "LOVE", "LAUGH", "ANGRY", "SAD", "IGNORE"
        """
        # Build persona using attributes or fallback
        persona = self._build_persona(cluster_id, agent_attrs)
        memory_blocks = self._memory_blocks(agent_attrs)

        # Get opinions on the post's topics if available
        opinion_instruction = ""
        if agent_attrs and "post_topics" in agent_attrs and agent_attrs["post_topics"]:
            topics = agent_attrs["post_topics"]
            opinions = agent_attrs.get("post_opinions", {})

            if topics and opinions:
                opinion_parts = []
                for topic in topics:
                    if topic in opinions:
                        opinion_parts.append(f"{topic}: {opinions[topic]}")

                if opinion_parts:
                    opinion_str = ", ".join(opinion_parts)
                    opinion_instruction = f" Your opinions on the discussed topics: {opinion_str}. Consider your viewpoint when deciding how to engage."

        # Get prompt templates from configuration
        search_action_config = self.prompts_config.get("decide_search_action", {})
        system_template = search_action_config.get("system_template")
        user_template = search_action_config.get("user_template")

        # Validate templates are configured
        if system_template is None or user_template is None:
            # Log warning and return default fallback
            logger.warning(
                "decide_search_action prompts not configured in llm_prompts.json, using default fallback"
            )
            return DEFAULT_FALLBACK_REACTION

        # Format templates
        system_msg = system_template.format(persona=persona) if system_template else ""
        user_msg = user_template.format(persona=persona, post_content=post_content)

        # Add opinion instruction if available
        if opinion_instruction:
            user_msg += opinion_instruction
        if memory_blocks["browse_context"]:
            user_msg += f"\n\nBrowsing memory:\n{memory_blocks['browse_context']}"

        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            chain = prompt | self.llm | StrOutputParser()
            result = chain.invoke({}).strip().upper()

            # Parse LLM response - look for valid actions
            if protocol_tokens.has_token(result, protocol_tokens.COMMENT):
                return "COMMENT"
            if protocol_tokens.has_token(result, protocol_tokens.SHARE):
                return "SHARE"
            if protocol_tokens.has_token(result, protocol_tokens.LOVE):
                return "LOVE"
            if protocol_tokens.has_token(result, protocol_tokens.LIKE):
                return "LIKE"
            if protocol_tokens.has_token(result, protocol_tokens.LAUGH):
                return "LAUGH"
            if protocol_tokens.has_token(result, protocol_tokens.ANGRY):
                return "ANGRY"
            if protocol_tokens.has_token(result, protocol_tokens.SAD):
                return "SAD"
            if protocol_tokens.has_token(result, protocol_tokens.IGNORE):
                return "IGNORE"

            # Default to fallback reaction if unclear
            return DEFAULT_FALLBACK_REACTION
        except Exception:
            # Fallback if LLM fails
            return DEFAULT_FALLBACK_REACTION

    def generate_secondary_follow_decision(
        self, cluster_id: int, post_content: str, is_currently_following: bool
    ) -> str:
        """
        Decide whether to follow or unfollow a post author based on interaction.

        This method is called after an agent has read or commented on a post,
        to determine if they want to establish or break a social tie with the author.

        Args:
            cluster_id: Cluster/persona ID of the agent
            post_content: Content of the post the agent interacted with
            is_currently_following: Whether the agent currently follows the author

        Returns:
            str: Decision - "follow", "unfollow", or "no_change"
        """
        # Get follow decision probabilities from configuration
        follow_config = self.prompts_config.get("generate_secondary_follow_decision", {})
        follow_prob = follow_config.get("follow_probability_when_not_following", 0.3)
        unfollow_prob = follow_config.get("unfollow_probability_when_following", 0.1)

        if not is_currently_following:
            # Not following yet, consider following
            if random.random() < follow_prob:
                return "follow"
        else:
            # Already following, consider unfollowing
            if random.random() < unfollow_prob:
                return "unfollow"

        return "no_change"

    def generate_reciprocal_follow_decision(
        self, cluster_id: int, source_agent_profile, action: str, agent_attrs: dict = None
    ) -> str:
        """
        Decide whether to reciprocate a direct follow/unfollow event based on the other agent profile.
        """
        persona = self._build_persona(cluster_id, agent_attrs)
        normalized_action = str(action or "").strip().lower()
        source_summary = self._format_other_agent_profile(source_agent_profile)
        if not source_summary or normalized_action not in {"follow", "unfollow"}:
            return "no_change"

        desired_reply = "FOLLOW" if normalized_action == "follow" else "UNFOLLOW"
        action_text = prompt_store.get(
            "reciprocal_action_follow"
            if normalized_action == "follow"
            else "reciprocal_action_unfollow"
        )
        prompt = prompt_store.prompt(
            "llm_service__generate_reciprocal_follow_decision__1",
            persona=persona,
            action_text=action_text,
            source_summary=source_summary,
            desired_reply=desired_reply,
        )
        try:
            result = self._generate_text(prompt).strip().upper()
        except Exception:
            return "no_change"

        if protocol_tokens.has_token(result, desired_reply):
            return normalized_action
        return "no_change"

    @staticmethod
    def _format_other_agent_profile(source_agent_profile) -> str:
        if isinstance(source_agent_profile, dict):
            data = source_agent_profile
        else:
            data = getattr(source_agent_profile, "__dict__", {}) or {}
        fields = [
            ("username", data.get("username")),
            ("age", data.get("age")),
            ("leaning", data.get("leaning")),
            ("language", data.get("language")),
            ("education_level", data.get("education_level")),
            ("profession", data.get("profession")),
            ("toxicity", data.get("toxicity")),
            ("archetype", data.get("archetype")),
        ]
        interests = data.get("interests")
        if isinstance(interests, (list, tuple)) and interests:
            if len(interests) == 2 and isinstance(interests[0], list):
                fields.append(("interests", ", ".join(str(item) for item in interests[0][:5])))
            else:
                fields.append(("interests", ", ".join(str(item) for item in list(interests)[:5])))
        custom_features = data.get("custom_features")
        if isinstance(custom_features, dict) and custom_features:
            fields.append(
                (
                    "custom_features",
                    ", ".join(
                        f"{key}:{value}"
                        for key, value in list(custom_features.items())[:5]
                        if str(key).strip()
                    ),
                )
            )
        return "\n".join(f"{key}={value}" for key, value in fields if value not in (None, ""))

    def extract_topics_from_article(self, article_title: str, article_summary: str) -> list:
        """
        Extract up to 2 topics from an article using LLM.

        Args:
            article_title: Title of the article
            article_summary: Summary/content of the article

        Returns:
            list: List of up to 2 topic strings
        """
        # Combine title and summary for analysis
        article_text = (
            f"Title: {article_title}\n\nSummary: {article_summary}"
            if article_summary
            else f"Title: {article_title}"
        )

        # Get prompts from configuration
        system_template = self.prompts_config["extract_article_topics"]["system_template"]
        user_template = self.prompts_config["extract_article_topics"]["user_template"]

        # Build prompts with article text
        prompt = ChatPromptTemplate.from_messages(
            [("system", system_template), ("user", user_template)]
        )
        chain = prompt | self.llm | StrOutputParser()

        try:
            response = chain.invoke({"article_text": article_text})
            # Parse response - split by comma and clean up
            topics = [t.strip() for t in response.split(",") if t.strip()]

            # Enforce single-word topics - take only the first word if multiple words present
            single_word_topics = []
            for topic in topics:
                # Split on whitespace and take the first word
                words = topic.split()
                if words:
                    # Take first word and convert to lowercase for consistency
                    single_word = words[0].lower()
                    # Remove any punctuation from the word
                    single_word = "".join(
                        char for char in single_word if char.isalnum() or char == "-" or char == "_"
                    )
                    if single_word:  # Only add if not empty after cleaning
                        single_word_topics.append(single_word)

            # Return up to 2 single-word topics
            return single_word_topics[:2]
        except Exception:
            # If extraction fails, return empty list
            return []

    def extract_emotions(self, text: str) -> list:
        """
        Extract emotions from text using LLM based on GoEmotions taxonomy.

        The model identifies which emotions from the GoEmotions taxonomy the text elicits.
        Returns a list of emotion names that apply to the given text.

        Args:
            text: Text content to analyze for emotions

        Returns:
            list: List of emotion names from GoEmotions taxonomy (e.g., ["joy", "excitement"])
        """
        # Get prompts from configuration
        system_template = self.prompts_config.get("extract_emotions", {}).get(
            "system_template",
            prompt_store.get("llm_service__extract_emotions__1"),
        )
        user_template = self.prompts_config.get("extract_emotions", {}).get(
            "user_template",
            prompt_store.get("llm_service__extract_emotions__2"),
        )

        # Build emotion list for the prompt
        emotion_list = "admiration, amusement, anger, annoyance, approval, caring, confusion, curiosity, desire, disappointment, disapproval, disgust, embarrassment, excitement, fear, gratitude, grief, joy, love, nervousness, optimism, pride, realization, relief, remorse, sadness, surprise, trust"

        # Build prompts
        prompt = ChatPromptTemplate.from_messages(
            [("system", system_template), ("user", user_template)]
        )
        chain = prompt | self.llm | StrOutputParser()

        try:
            response = chain.invoke({"text": text, "emotion_list": emotion_list})
            # Parse response - split by comma and clean up
            emotions = [e.strip().lower() for e in response.split(",") if e.strip()]
            # Filter to only valid emotions from the taxonomy
            valid_emotions = emotion_list.split(", ")
            emotions = [e for e in emotions if e in valid_emotions]
            return emotions
        except Exception:
            # If extraction fails, return empty list
            return []

    def describe_image(self, image_url: str) -> Optional[str]:
        """
        Generate a description of an image using the vision LLM.

        This method uses the llm_v (vision) model to analyze and describe an image
        from a given URL. The description is generated in English.

        Args:
            image_url: URL of the image to describe

        Returns:
            Optional[str]: Description of the image, or None if vision LLM not available or error occurs
        """
        # Check if vision LLM is available
        if not self.llm_v:
            logger.warning(" Vision LLM (llm_v) not configured, cannot describe image")
            return None

        # Get prompts from configuration with defaults
        describe_image_config = self.prompts_config.get(
            "describe_image", DEFAULT_IMAGE_DESCRIPTION_PROMPTS
        )
        system_template = describe_image_config.get(
            "system_template", DEFAULT_IMAGE_DESCRIPTION_PROMPTS["system_template"]
        )
        user_template = describe_image_config.get(
            "user_template", DEFAULT_IMAGE_DESCRIPTION_PROMPTS["user_template"]
        )

        # Format templates
        system_msg = system_template
        user_msg = user_template.format(url=image_url)

        # Build prompts
        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            logger.info(f" Calling vision LLM to describe image: {image_url[:80]}...")
            chain = prompt | self.llm_v | StrOutputParser()
            description = chain.invoke({})

            if description:
                result = description.strip()
                logger.info(f" Vision LLM returned description ({len(result)} chars)")
                return result
            else:
                logger.warning(" Vision LLM returned empty description")
                return None
        except Exception as e:
            # If description fails, return None
            logger.error(f" Vision LLM failed to describe image: {e}")
            import traceback

            traceback.print_exc()
            return None

    def infer_article_opinion(
        self, article_content: str, topic_name: str, opinion_groups: dict
    ) -> float:
        """
        Infer opinion on a topic from article content using discrete opinion categories.

        Uses LLM to classify the article's stance on a topic using predefined opinion groups,
        then maps the selected category to a numeric value in [0, 1] range.

        Args:
            article_content: Article text to analyze (first 1000 chars)
            topic_name: Topic to infer opinion about
            opinion_groups: Dict mapping opinion labels to [min, max] ranges
                          e.g., {"Strongly against": [0.0, 0.2], "Neutral": [0.4, 0.6], ...}

        Returns:
            float: Opinion value in [0, 1] range (midpoint of selected category range)
        """
        try:
            # Get prompts from configuration
            config = self.prompts_config.get("infer_article_opinion", {})
            system_template = config.get(
                "system_template",
                prompt_store.get("llm_service__infer_article_opinion__1"),
            )
            user_template = config.get(
                "user_template",
                "Analyze this article and determine its stance on the topic '{topic}'.\n\n"
                + "Article excerpt:\n{article_text}\n\n"
                + prompt_store.get("llm_service__infer_article_opinion__2")
                + "Your choice (ONE WORD ONLY):",
            )

            # Format opinion options for prompt
            opinion_options = "\n".join([f"- {label}" for label in opinion_groups.keys()])

            # Truncate article content
            article_excerpt = (
                article_content[:1000] if len(article_content) > 1000 else article_content
            )

            # Build prompt
            prompt = ChatPromptTemplate.from_messages(
                [("system", system_template), ("user", user_template)]
            )

            chain = prompt | self.llm | StrOutputParser()
            response = chain.invoke(
                {
                    "topic": topic_name,
                    "article_text": article_excerpt,
                    "opinion_options": opinion_options,
                }
            ).strip()

            # Find which opinion group the LLM selected
            response_lower = response.lower()
            selected_group = None
            for label in opinion_groups.keys():
                if label.lower() in response_lower:
                    selected_group = label
                    break

            if selected_group and selected_group in opinion_groups:
                # Map to numeric value using midpoint of range
                range_values = opinion_groups[selected_group]
                opinion_value = (range_values[0] + range_values[1]) / 2.0
                return opinion_value
            else:
                # LLM response didn't match any category, use random
                import random

                return random.random()

        except Exception:
            # If extraction fails, return random value
            import random

            return random.random()

    def generate_image_commentary(
        self,
        image_description: str,
        topics: List[str] = None,
        agent_attrs: dict = None,
        cluster_id: int = 0,
    ) -> str:
        """
        Generate commentary for sharing an image on social media.

        Uses the agent's persona to create engaging content that references the image.

        Args:
            image_description: Description of the image from the database
            topics: Optional list of topic names related to the image
            agent_attrs: Optional dict with agent attributes for persona building
            cluster_id: Agent cluster ID for fallback persona

        Returns:
            str: Generated commentary text
        """
        # Build persona
        persona = self._build_persona(cluster_id, agent_attrs)

        # Get toxicity level
        toxicity = ""
        if agent_attrs and "toxicity" in agent_attrs:
            toxicity_level = agent_attrs.get("toxicity", "").lower()
            if toxicity_level in ["low", "medium", "high"]:
                toxicity = toxicity_level

        # Build topics instruction
        topics_instruction = ""
        if topics:
            topics_str = ", ".join(topics)
            topics_instruction = f"Related topics: {topics_str}. "

        # Get prompts from configuration
        config = self.prompts_config.get("generate_image_commentary", {})
        system_template = config.get(
            "system_template", prompt_store.get("llm_service__generate_image_commentary__1")
        )
        user_template = config.get(
            "user_template",
            prompt_store.get("llm_service__generate_image_commentary__2"),
        )

        # Format templates
        system_msg = system_template.format(persona=persona, toxicity=toxicity)
        user_msg = user_template.format(
            image_description=image_description, topics_instruction=topics_instruction
        )

        # Build prompts
        prompt = ChatPromptTemplate.from_messages([("system", system_msg), ("user", user_msg)])

        try:
            chain = prompt | self.llm | StrOutputParser()
            commentary = chain.invoke({})
            return commentary.strip() if commentary else "IMAGE"
        except Exception as e:
            # If generation fails, return fallback
            logger.error(f" Failed to generate image commentary: {e}")
            return "IMAGE"

    def evaluate_opinion(
        self,
        agent_opinion: str,
        author_opinion: str,
        post_text: str,
        topic: str,
        peers_opinions: list = None,
    ) -> str:
        """
        Evaluate how an agent's opinion should change after reading a post.

        Uses LLM to determine if the agent agrees, disagrees, or remains neutral
        about the expressed opinion in the post.

        Args:
            agent_opinion: Agent's current opinion label (e.g., "Neutral", "In favor")
            author_opinion: Post author's opinion label
            post_text: Content of the post being evaluated
            topic: Topic name being discussed
            peers_opinions: Optional list of (opinion_label, count) tuples for neighbors

        Returns:
            str: LLM response - "AGREE", "DISAGREE", or "NEUTRAL"
        """
        # Build the evaluation prompt
        prompt_text = (
            f"Read the following text on the topic '{topic.upper()}': '{post_text}'.\n"
            f"The author has opinion '{author_opinion}' on the topic.\n"
            f"Your initial opinion is '{agent_opinion}'"
        )

        # Add peers' opinions if provided (evaluation_scope="neighbors")
        if peers_opinions and len(peers_opinions) > 0:
            prompt_text += "\n\nThe following are the opinions of your friends:\n"
            for op, count in peers_opinions:
                prompt_text += f"Opinion: '{op}' ({count})\n"

        prompt_text += prompt_store.get("llm_service__evaluate_opinion__1")

        # Get prompts from configuration with defaults
        system_template = self.prompts_config.get("evaluate_opinion", {}).get(
            "system_template",
            prompt_store.get("llm_service__evaluate_opinion__2"),
        )

        prompt = ChatPromptTemplate.from_messages(
            [("system", system_template), ("user", prompt_text)]
        )

        try:
            chain = prompt | self.llm | StrOutputParser()
            response = chain.invoke({}).strip().upper()

            # Parse response - look for valid reactions
            if protocol_tokens.has_token(response, protocol_tokens.AGREE):
                return "AGREE"
            elif protocol_tokens.has_token(response, protocol_tokens.DISAGREE):
                return "DISAGREE"
            elif protocol_tokens.has_token(response, protocol_tokens.NEUTRAL):
                return "NEUTRAL"

            # Default to neutral if unclear
            return "NEUTRAL"
        except Exception as e:
            logger.error(f" Failed to evaluate opinion: {e}")
            return "NEUTRAL"
