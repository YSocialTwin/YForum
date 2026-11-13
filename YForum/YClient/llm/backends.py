"""Backends of the direct calls: the HTTP/Ollama transport of the reference and the deterministic stub."""

from typing import Any, Dict

from YForum.YClient.llm import compat


class CompatBackend:
    """OpenAI-compatible servers (vLLM, llama.cpp, hosted) and Ollama, through the reference's transport."""

    def complete(self, *, system: str, user: str, llm_config: Dict[str, Any]) -> str:
        return compat._invoke_text_model(
            llm_config=llm_config, system_prompt=system, user_prompt=user
        )

    def vision(self, *, system: str, user: str, llm_config: Dict[str, Any]) -> str:
        return compat._invoke_vision_model(
            llm_config=llm_config, system_prompt=system, user_prompt=user
        )
