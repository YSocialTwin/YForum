# Provenance: adapted from YSimulator YSimulator/YServer/services/memory_embedding_provider.py (commit 2fc1721), with the model resolution and the batch call of YServerReddit y_server/memory_embedding.py (commit efc237a).
# Changes: the provider of YSimulator (lazy Ollama client, ``encode``) gains ``embed_text`` and ``embed_texts`` (one call for a list) and the resolution of the model name among the installed ones (embeddinggemma, snowflake-arctic-embed, nomic-embed-text, mxbai-embed-large, any "embed" model), which the forum server does; ``FakeEmbeddingProvider`` (deterministic, no network) serves the tests and the offline runs; cosine and lexical relevance are the same functions
"""Embeddings of the agent memory: Ollama (``embeddinggemma`` by default) through a provider that degrades gracefully.

If the model cannot be reached the provider reports ``available == False`` and returns ``None`` embeddings, and the
callers use the lexical fallback. ``FakeEmbeddingProvider`` is a deterministic stand-in (hashed bag of words) for tests
and offline runs: it is *not* multilingual, so the Italian/English recall criterion needs the real model.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from typing import List, Optional

PREFERRED_MODELS = (
    "embeddinggemma",
    "snowflake-arctic-embed:110m",
    "snowflake-arctic-embed",
    "nomic-embed-text",
    "mxbai-embed-large",
)


def normalize_embedding_host(value) -> str:
    host = str(value or "").strip()
    if not host:
        return ""
    if not host.startswith("http://") and not host.startswith("https://"):
        host = f"http://{host}"
    host = host.rstrip("/")
    if host.endswith("/v1"):
        host = host[:-3].rstrip("/")
    return host


def cosine_similarity(vec_a, vec_b) -> float:
    if not isinstance(vec_a, list) or not isinstance(vec_b, list):
        return 0.0
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = norm_a = norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        try:
            fa, fb = float(a), float(b)
        except Exception:
            continue
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return float(dot / (math.sqrt(norm_a) * math.sqrt(norm_b)))


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def collapse_uuids(value: str) -> str:
    return _UUID.sub(lambda m: "u" + m.group(0)[:8], value)


def lexical_tokens(value) -> set:
    """Word tokens; a UUID counts as one token (the reference ids are integers, one token each: DV-12 note)."""
    lowered = collapse_uuids(str(value or "").lower())
    return set(re.findall(r"[a-z0-9]+", lowered))


def lexical_relevance(query_text: str, memory_text: str) -> float:
    if not isinstance(query_text, str) or not isinstance(memory_text, str):
        return 0.0
    q_tokens = lexical_tokens(query_text)
    m_tokens = lexical_tokens(memory_text)
    if not q_tokens or not m_tokens:
        return 0.0
    overlap = len(q_tokens & m_tokens)
    if overlap <= 0:
        return 0.0
    return float(overlap / math.sqrt(len(q_tokens) * len(m_tokens)))


class MemoryEmbeddingProvider:
    """Lazy embedding provider backed by Ollama."""

    def __init__(self, model_name: Optional[str] = None, host: Optional[str] = None):
        self.model_name = str(model_name or "").strip()
        self.requested_model_name = self.model_name
        self.host = normalize_embedding_host(host)
        self._client = None
        self._available: Optional[bool] = None
        self._lock = threading.Lock()
        self._last_error: Optional[str] = None
        if not self.model_name or not self.host:
            self._available = False
            self._last_error = "embedding service not configured"

    @property
    def available(self) -> bool:
        if self._available is None:
            self._ensure_client()
        return bool(self._available)

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @staticmethod
    def _installed_model_names(client) -> List[str]:
        try:
            listing = client.list()
        except Exception:
            return []
        models = getattr(listing, "models", None)
        if models is None and isinstance(listing, dict):
            models = listing.get("models")
        if not isinstance(models, list):
            return []
        names = []
        for model in models:
            name = getattr(model, "model", None)
            if name is None and isinstance(model, dict):
                name = model.get("model") or model.get("name")
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
        return names

    def _resolve_model_name(self, client) -> str:
        installed = self._installed_model_names(client)
        if not installed:
            return self.model_name
        lowered = {name.lower(): name for name in installed}
        candidates = [
            c.strip()
            for c in (self.requested_model_name, self.model_name, *PREFERRED_MODELS)
            if isinstance(c, str) and c.strip()
        ]
        for candidate in candidates:
            exact = lowered.get(candidate.lower())
            if exact:
                return exact
            prefix = f"{candidate.lower()}:"
            for lowered_name, original in lowered.items():
                if lowered_name.startswith(prefix):
                    return original
        for name in installed:
            if "embed" in name.lower():
                return name
        return self.model_name

    def _ensure_client(self):
        if self._available is False:
            return None
        if self._client is not None:
            return self._client
        with self._lock:
            if self._available is False:
                return None
            if self._client is not None:
                return self._client
            try:
                from ollama import Client as OllamaClient
            except Exception as exc:
                self._available = False
                self._last_error = f"ollama import failed: {exc}"
                return None
            try:
                client = OllamaClient(host=self.host)
                self.model_name = self._resolve_model_name(client)
                client.embed(model=self.model_name, input="test")
                self._client = client
                self._available = True
            except Exception as exc:
                self._client = None
                self._available = False
                self._last_error = f"ollama connect/embed failed ({self.model_name}): {exc}"
            return self._client

    def embed_text(self, text: str) -> Optional[List[float]]:
        if not isinstance(text, str) or not text.strip():
            return None
        client = self._ensure_client()
        if client is None:
            return None
        try:
            response = client.embed(model=self.model_name, input=text.strip())
            return [float(x) for x in response.embeddings[0]]
        except Exception:
            return None

    encode = embed_text  # the name of the YSimulator provider

    def embed_texts(self, texts) -> list:
        if not isinstance(texts, list) or not texts:
            return []
        client = self._ensure_client()
        if client is None:
            return [None for _ in texts]
        clean = [str(t).strip() if isinstance(t, str) else "" for t in texts]
        try:
            response = client.embed(model=self.model_name, input=clean)
        except Exception:
            return [None for _ in texts]
        out = []
        for row in response.embeddings:
            try:
                out.append([float(x) for x in row])
            except Exception:
                out.append(None)
        return out


class FakeEmbeddingProvider:
    """Deterministic hashed bag-of-words embedding (tests, offline runs). Same interface as the Ollama provider."""

    model_name = "fake-embedding"
    last_error = None
    available = True

    def __init__(self, dim: int = 64):
        self.dim = int(dim)

    def embed_text(self, text: str) -> Optional[List[float]]:
        if not isinstance(text, str) or not text.strip():
            return None
        vec = [0.0] * self.dim
        for token in re.findall(r"\w+", text.lower()):
            digest = hashlib.sha1(token.encode("utf-8")).digest()
            vec[int.from_bytes(digest[:4], "big") % self.dim] += 1.0
        return vec if any(vec) else None

    encode = embed_text

    def embed_texts(self, texts) -> list:
        return [self.embed_text(t) for t in (texts or [])]


class NoEmbeddingProvider(MemoryEmbeddingProvider):
    """Not configured: ``available`` is False and every embedding is ``None`` (the lexical fallback runs)."""

    def __init__(self):
        super().__init__(None, None)


def provider_from_settings(settings) -> MemoryEmbeddingProvider:
    """The provider of the ``memory_embeddings`` section of the server configuration (service, host, model)."""
    settings = settings if isinstance(settings, dict) else {}
    service = str(settings.get("service") or "").strip().lower()
    host = normalize_embedding_host(settings.get("host"))
    model = str(settings.get("model") or "").strip()
    if service == "fake":
        return FakeEmbeddingProvider()  # type: ignore[return-value]
    if service == "ollama" and host and model:
        return MemoryEmbeddingProvider(model, host)
    return NoEmbeddingProvider()
