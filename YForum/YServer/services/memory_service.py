# Provenance: adapted from YServerReddit y_server/routes/content_management.py (commit efc237a).
# Changes: the ten /memory/* routes (memory_reset, memory_event, memory_social_upsert, memory_thread_upsert, memory_community_get, memory_community_update, memory_item_upsert, memory_search, memory_get_context, memory_events_recent) as methods of a service over a repository, without Flask; identifiers are UUID strings (D-1); the 400/404/422 answers are InvalidRequest with the reference body; the embedding backend is the provider of memory_embedding.py (the background indexer is MemoryIndexer); memory_get_context with other_user_id works (the reference answers 500 always, DV-12) unless memory_reference_get_context_500 is set
"""Run-scoped agent memory (F9): the ``/memory/*`` routes of YServerReddit as a service.

Write policies kept from the reference: the cold-start window (the first N events of an agent are imprinted with
importance >= 0.70 and then decay), the filter of texts that look like prompt scaffolding (rejected with 422 when
nothing is left), importance estimation, ``pending``/``ready``/``failed`` embeddings. Retrieval: semantic when the
query has an embedding, lexical otherwise; score = 0.55 relevance + 0.25 recency (half life in rounds) + 0.20 importance.
"""

import json
import math
import os
import threading
from typing import Any, Dict, List, Optional

from YForum.YServer.memory_embedding import (
    NoEmbeddingProvider,
    cosine_similarity,
    lexical_relevance,
    provider_from_settings,
)
from YForum.YServer.services.common import is_id
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.memory_policies import (
    EVENT_TYPES,
    ITEM_TYPES,
    build_memory_query_variants,
    estimate_importance,
    humanize_memory_text,
    json_loads_maybe,
    lexical_match_details,
    normalize_event_text,
    normalize_memory_query_text,
    normalize_username,
)
from YForum.YServer.services.text_guard import (
    payload_has_prompt_scaffold,
    prompt_scaffold_body,
    sanitize_generated_text,
)

W_REL, W_REC, W_IMP = 0.55, 0.25, 0.20


def _bad(message: str, status: int = 400) -> InvalidRequest:
    return InvalidRequest(message, status, {"status": status, "error": message})


def _ident(value) -> Optional[str]:
    """An identifier, or ``None`` (the reference's ``_to_int_or_none`` on a value that is not an id)."""
    return value if isinstance(value, str) and is_id(value) else None


def _int_or_none(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _data(data) -> dict:
    return data if isinstance(data, dict) else {}


def _run_id(data) -> str:
    run_id = (
        (data.get("run_id") or "").strip()
        if isinstance(data.get("run_id"), (str, type(None)))
        else ""
    )
    if not run_id:
        raise _bad("run_id required")
    return run_id


def _json_field(value) -> Optional[str]:
    """The text column of a structured field: dict/list as JSON, a string sanitised, anything else ``None``."""
    if isinstance(value, (list, dict)):
        try:
            return json.dumps(value)
        except Exception:
            return None
    if isinstance(value, str):
        return sanitize_generated_text(value, max_len=4000) or None
    return None


class MemoryService:
    def __init__(self, services):
        self.repo = services.memory_repo
        self.config = services.config
        self.logger = services.logger
        self.embedder = getattr(services, "memory_embedder", None) or provider_from_settings(
            self.config.memory_embeddings
        )
        self.indexer = MemoryIndexer(self.repo, lambda: self.embedder, self.logger)
        self._started = False

    # ---- plumbing -----------------------------------------------------------------------------------------------------

    def set_embedder(self, provider) -> None:
        """Replace the embedding provider (a test, or a configuration change of the experiment)."""
        self.embedder = provider if provider is not None else NoEmbeddingProvider()

    def _ensure(self) -> None:
        if not self._started and self.config.memory_indexer:
            self._started = True
            self.indexer.start()

    def _half_life(self, data) -> float:
        raw = data.get("recency_half_life_rounds")
        if raw is None:
            raw = self.config.extra.get("memory_recency_half_life_rounds")
        if raw is None:
            raw = os.environ.get("MEMORY_RECENCY_HALF_LIFE_ROUNDS", "96")
        try:
            value = float(raw)
        except Exception:
            value = 96.0
        return value if value > 0.0 else 96.0

    # ---- routes -------------------------------------------------------------------------------------------------------

    def reset(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        self.repo.reset(_run_id(data))
        return {"status": 200}

    def event(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        round_id = _int_or_none(data.get("round_id"))
        actor = _ident(data.get("actor_user_id"))
        if round_id is None or actor is None:
            raise _bad("round_id and actor_user_id required")
        event_type = str(data.get("event_type") or "").strip().lower()
        if event_type not in EVENT_TYPES:
            raise _bad("invalid event_type")
        try:
            window = int(data.get("cold_start_window", 5))
        except Exception:
            window = 5
        window = max(1, min(1000, window))

        target, root = _ident(data.get("target_user_id")), _ident(data.get("thread_root_id"))
        target_post, actor_post = _ident(data.get("target_post_id")), _ident(
            data.get("actor_post_id")
        )
        relation = data.get("relation_label")
        relation = relation.strip().lower()[:16] if isinstance(relation, str) else None
        tone = data.get("tone_label")
        tone = tone.strip().lower()[:16] if isinstance(tone, str) else None

        topics_json = topics_payload = None
        topics = data.get("topics")
        if payload_has_prompt_scaffold(topics):
            topics = None
        if isinstance(topics, (list, dict)):
            try:
                topics_json, topics_payload = json.dumps(topics), topics
            except Exception:
                topics_json = None
        elif isinstance(topics, str):
            topics_json = topics
            topics_payload = json_loads_maybe(topics)
            if topics_payload is None:
                topics_payload = topics

        claim = data.get("salient_claim")
        claim = (
            (sanitize_generated_text(claim, max_len=200) or None)
            if isinstance(claim, str)
            else None
        )
        try:
            weight = float(data.get("weight", 1.0))
        except Exception:
            weight = 1.0

        text = data.get("event_text")
        text = sanitize_generated_text(text, max_len=4000) if isinstance(text, str) else ""
        shown_topics = topics_payload if topics_payload is not None else topics_json
        if not text:
            text = normalize_event_text(
                event_type=event_type,
                actor_user_id=actor,
                target_user_id=target,
                thread_root_id=root,
                target_post_id=target_post,
                actor_post_id=actor_post,
                relation_label=relation,
                tone_label=tone,
                salient_claim=claim,
                topics=shown_topics,
            )
            text = sanitize_generated_text(text, max_len=4000)
        if not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("event_text"))

        try:
            importance = float(data.get("importance"))
        except Exception:
            importance = estimate_importance(
                event_type=event_type,
                relation_label=relation,
                tone_label=tone,
                topics=shown_topics,
                salient_claim=claim,
                polarizing_issues=json_loads_maybe(self.repo.latest_digest_polarizing(run_id)),
            )
        importance = max(0.0, min(1.0, float(importance)))
        result = self.repo.add_event(
            {
                "run_id": run_id,
                "round_id": round_id,
                "actor_user_id": actor,
                "target_user_id": target,
                "thread_root_id": root,
                "target_post_id": target_post,
                "actor_post_id": actor_post,
                "event_type": event_type,
                "relation_label": relation,
                "tone_label": tone,
                "topics_json": topics_json,
                "salient_claim": claim,
                "weight": weight,
                "event_text": text[:4000],
                "importance": importance,
            },
            window,
            self.embedder,
        )
        return {"status": 200, **result}

    def social_upsert(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        agent, other = _ident(data.get("agent_user_id")), _ident(data.get("other_user_id"))
        if agent is None or other is None:
            raise _bad("agent_user_id and other_user_id required")
        fields: Dict[str, Any] = {}
        for key in ("affinity", "conflict", "humor", "trust"):
            if key in data:
                try:
                    fields[key] = float(data.get(key))
                except Exception:
                    pass
        if "last_relation_label" in data and isinstance(data.get("last_relation_label"), str):
            fields["last_relation_label"] = data["last_relation_label"].strip().lower()[:16]
        for key in (
            "last_round_id",
            "updated_round_placeholder",
            "last_updated_round",
            "event_count",
        ):
            if key in data and key != "updated_round_placeholder":
                try:
                    fields[key] = int(data.get(key))
                except Exception:
                    pass
        if "last_thread_root_id" in data:
            root = _ident(data.get("last_thread_root_id"))
            if root is not None:
                fields["last_thread_root_id"] = root
        if "summary_text" in data:
            summary = data.get("summary_text")
            if summary is None:
                fields["summary_text"] = None
            elif isinstance(summary, str):
                fields["summary_text"] = sanitize_generated_text(summary, max_len=4000) or None
        if "evidence_tail" in data:
            evidence = data.get("evidence_tail")
            if evidence is None or payload_has_prompt_scaffold(evidence):
                fields["evidence_tail_json"] = None
            else:
                value = _json_field(evidence)
                if value is not None or isinstance(evidence, str):
                    fields["evidence_tail_json"] = value
        self.repo.upsert_social(run_id, agent, other, fields)
        return {"status": 200}

    def thread_upsert(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        agent, root = _ident(data.get("agent_user_id")), _ident(data.get("thread_root_id"))
        if agent is None or root is None:
            raise _bad("agent_user_id and thread_root_id required")
        fields: Dict[str, Any] = {}
        if "gist_text" in data:
            gist = data.get("gist_text")
            if gist is None:
                fields["gist_text"] = None
            elif isinstance(gist, str):
                fields["gist_text"] = sanitize_generated_text(gist, max_len=4000) or None
        if "my_role" in data and isinstance(data.get("my_role"), str):
            fields["my_role"] = data["my_role"].strip().lower()[:16]
        for key, column in (
            ("participants_top", "participants_top_json"),
            ("entry_points", "entry_points_json"),
        ):
            if key in data:
                value = data.get(key)
                if value is None or payload_has_prompt_scaffold(value):
                    fields[column] = None
                else:
                    stored = _json_field(value)
                    if stored is not None or isinstance(value, str):
                        fields[column] = stored
        if "last_seen_round_id" in data:
            try:
                fields["last_seen_round_id"] = int(data.get("last_seen_round_id"))
            except Exception:
                pass
        self.repo.upsert_thread(run_id, agent, root, fields)
        return {"status": 200}

    def community_get(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        digest = self.repo.get_digest(run_id)
        if digest is None:
            raise InvalidRequest("not found", 404, {"status": 404})
        return {
            "status": 200,
            "run_id": run_id,
            "round_id": digest["round_id"],
            "digest_text": digest["digest_text"],
            "top_topics": digest["top_topics_json"],
            "norms": digest["norms_json"],
            "memes": digest["memes_json"],
            "polarizing_issues": digest["polarizing_issues_json"],
        }

    def community_update(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        round_id = data.get("round_id")
        try:
            round_id = int(round_id) if round_id is not None else None
        except Exception:
            round_id = None
        fields: Dict[str, Any] = {}
        for field, column in (
            ("digest_text", "digest_text"),
            ("top_topics", "top_topics_json"),
            ("norms", "norms_json"),
            ("memes", "memes_json"),
            ("polarizing_issues", "polarizing_issues_json"),
        ):
            value = data.get(field)
            if value is None:
                continue
            if payload_has_prompt_scaffold(value):
                fields[column] = None
                continue
            stored = _json_field(value)
            if stored is not None or isinstance(value, str):
                fields[column] = stored
        self.repo.update_digest(run_id, round_id, fields)
        return {"status": 200}

    def item_upsert(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        agent = _ident(data.get("agent_user_id"))
        if agent is None:
            raise _bad("agent_user_id required")
        item_type = str(data.get("item_type") or "").strip().lower()
        if item_type not in ITEM_TYPES:
            raise _bad("invalid item_type")
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise _bad("text required")
        text = sanitize_generated_text(text, max_len=4000)
        if not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("text"))

        round_id = _int_or_none(data.get("round_id"))
        recency = _int_or_none(data.get("recency_anchor_round"))
        accessed = _int_or_none(data.get("last_accessed_round"))
        access_count = _int_or_none(data.get("access_count"))
        try:
            importance = float(data.get("importance"))
        except Exception:
            importance = 0.5 if item_type == "reflection" else 0.35
        importance = max(0.0, min(1.0, importance))

        metadata = data.get("metadata")
        metadata = None if payload_has_prompt_scaffold(metadata) else metadata
        tags = data.get("topic_tags")
        tags = None if payload_has_prompt_scaffold(tags) else tags

        embedding_json = embedding_dim = embedding_model = None
        status = "pending"
        emb = data.get("embedding")
        if isinstance(emb, list) and emb:
            try:
                embedding_json = json.dumps([float(x) for x in emb])
                embedding_dim = len(emb)
                embedding_model = str(
                    data.get("embedding_model") or self.embedder.model_name
                ).strip()[:64]
                status = "ready"
            except Exception:
                embedding_json = embedding_dim = embedding_model = None
                status = "pending"
        values = {
            "item_type": item_type,
            "text": text[:4000],
            "metadata_json": _json_field(metadata),
            "source_event_id": _ident(data.get("source_event_id")),
            "thread_root_id": _ident(data.get("thread_root_id")),
            "other_user_id": _ident(data.get("other_user_id")),
            "topic_tags_json": _json_field(tags),
            "round_id": round_id,
            "importance": importance,
            "recency_anchor_round": recency if recency is not None else round_id,
            "last_accessed_round": accessed if accessed is not None else round_id,
            "access_count": access_count if access_count is not None else 0,
            "embedding_json": embedding_json,
            "embedding_dim": embedding_dim,
            "embedding_model": embedding_model,
            "embedding_status": status,
            "force_sync_embedding": bool(data.get("force_sync_embedding", False)),
        }
        out = self.repo.upsert_item(_ident(data.get("id")), run_id, agent, values, self.embedder)
        return {"status": 200, **out}

    def search(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        agent = _ident(data.get("agent_user_id"))
        if agent is None:
            raise _bad("agent_user_id required")
        query_text = data.get("query_text")
        if not isinstance(query_text, str) or not query_text.strip():
            raise _bad("query_text required")
        query_text = query_text.strip()
        query_normalized = normalize_memory_query_text(query_text)
        variants = build_memory_query_variants(query_text)

        other, root = _ident(data.get("other_user_id")), _ident(data.get("thread_root_id"))
        window = _int_or_none(data.get("time_window_rounds"))
        current_round = _int_or_none(data.get("round_id"))
        k = _int_or_none(data.get("k")) or 8
        max_chars = _int_or_none(data.get("max_chars")) or 1200
        include_tail = bool(data.get("include_evidence_tail", False))
        k = 8 if k <= 0 else min(k, 40)
        max_chars = 1200 if max_chars <= 0 else min(max_chars, 6000)

        types = data.get("types")
        if isinstance(types, str):
            types = [types]
        if not isinstance(types, list) or not types:
            types = list(ITEM_TYPES)
        types = [
            t for t in (str(t).strip().lower() for t in types if str(t).strip()) if t in ITEM_TYPES
        ]
        if not types:
            types = list(ITEM_TYPES)

        tags_filter = data.get("topic_tags")
        if isinstance(tags_filter, str):
            parsed = json_loads_maybe(tags_filter)
            if isinstance(parsed, list):
                tags_filter = parsed
            elif tags_filter.strip():
                tags_filter = [tags_filter.strip()]
            else:
                tags_filter = None
        tags_filter = (
            {str(x).strip().lower() for x in tags_filter if str(x).strip()}
            if isinstance(tags_filter, list)
            else None
        )

        candidates, current_round = self.repo.search_candidates(
            run_id, agent, types, other, root, current_round, window
        )
        if tags_filter:
            kept = []
            for item in candidates:
                parsed = json_loads_maybe(item["topic_tags_json"])
                if not isinstance(parsed, list):
                    continue
                if {str(x).strip().lower() for x in parsed if str(x).strip()} & tags_filter:
                    kept.append(item)
            candidates = kept

        query_embedding = self.embedder.embed_text(query_text)
        has_embedding = isinstance(query_embedding, list) and bool(query_embedding)
        half_life = self._half_life(data)
        decay = math.log(2.0) / half_life
        counts = {"ready": 0, "pending": 0, "failed": 0}
        lexical_candidates: List[Dict[str, Any]] = []
        results = []
        for item in candidates:
            if item["embedding_status"] in counts:
                counts[item["embedding_status"]] += 1
            text = (item["text"] or "").strip()
            text_norm = normalize_memory_query_text(text)
            relevance = 0.0
            vector = json_loads_maybe(item["embedding_json"])
            if has_embedding and isinstance(vector, list):
                relevance = cosine_similarity(query_embedding, vector)
            else:
                best = {"score": 0.0, "matched_terms": [], "query_variant": ""}
                for variant in variants:
                    details = lexical_match_details(variant, text_norm)
                    if float(details.get("score") or 0.0) > float(best["score"] or 0.0):
                        best = {
                            "score": float(details["score"]),
                            "matched_terms": details.get("matched_terms") or [],
                            "query_variant": variant,
                        }
                relevance = max(
                    float(best["score"] or 0.0), float(lexical_relevance(query_text, text) or 0.0)
                )
                lexical_candidates.append(
                    {
                        "item_id": item["id"],
                        "score": float(relevance),
                        "round_id": item["round_id"],
                        "thread_root_id": item["thread_root_id"],
                        "matched_terms": best["matched_terms"],
                        "query_variant": best["query_variant"],
                        "text": text[:140],
                        "_seq": item["seq"],
                    }
                )
            if current_round is not None and item["round_id"] is not None:
                recency = math.exp(
                    -decay * float(max(0, int(current_round) - int(item["round_id"])))
                )
            else:
                recency = 1.0
            try:
                importance = float(item["importance"] or 0.0)
            except Exception:
                importance = 0.0
            importance = max(0.0, min(1.0, importance))
            score = (W_REL * relevance) + (W_REC * recency) + (W_IMP * importance)
            metadata = json_loads_maybe(item["metadata_json"])
            supporting: List[str] = []
            if isinstance(metadata, dict) and isinstance(
                metadata.get("supporting_event_ids"), list
            ):
                supporting = [x for x in metadata["supporting_event_ids"] if _ident(x)]
            if not supporting and item["source_event_id"] is not None:
                supporting = [item["source_event_id"]]
            results.append(
                {
                    "item": item,
                    "score": float(score),
                    "relevance": float(relevance),
                    "recency": float(recency),
                    "importance": float(importance),
                    "supporting_event_ids": supporting[:16],
                }
            )
        results.sort(key=lambda r: (r["score"], r["importance"], r["item"]["seq"]), reverse=True)
        top = results[:k]
        self.repo.touch([r["item"]["id"] for r in top], current_round)

        user_ids = {agent}
        for row in top:
            item = row["item"]
            if item["other_user_id"] is not None:
                user_ids.add(item["other_user_id"])
            metadata = json_loads_maybe(item["metadata_json"])
            if isinstance(metadata, dict):
                for key in ("target_user_id", "actor_user_id"):
                    if _ident(metadata.get(key)):
                        user_ids.add(metadata[key])
        user_map = self.repo.user_map(user_ids)

        payload: List[Dict[str, Any]] = []
        brief = ["[MEMORY SEARCH BRIEF]"]
        for row in top:
            item = row["item"]
            raw = (item["text"] or "").strip()
            humanized = humanize_memory_text(raw, user_map)
            shown = humanized if len(humanized) <= 280 else humanized[:277].rstrip() + "..."
            rid = item["round_id"] if item["round_id"] is not None else "?"
            prefix = f"- ({item['item_type']}, r{rid}, s={row['score']:.2f})"
            metadata = json_loads_maybe(item["metadata_json"])
            if include_tail and isinstance(metadata, dict):
                evidence = metadata.get("evidence_tail")
                if isinstance(evidence, list):
                    for ev in evidence[-2:]:
                        if isinstance(ev, dict):
                            claim = str(ev.get("salient_claim") or "").strip()
                            if claim:
                                if len(claim) > 160:
                                    claim = claim[:157].rstrip() + "..."
                                brief.append("  evidence: " + claim)
            target = item["other_user_id"]
            actor = target_post = actor_post = None
            if isinstance(metadata, dict):
                if _ident(metadata.get("target_user_id")):
                    target = metadata["target_user_id"]
                actor = _ident(metadata.get("actor_user_id"))
                target_post = _ident(metadata.get("target_post_id"))
                actor_post = _ident(metadata.get("actor_post_id"))
            other_name = normalize_username(user_map.get(item["other_user_id"]))
            target_name = normalize_username(user_map.get(target)) or other_name
            actor_name = normalize_username(user_map.get(actor))
            bits = []
            if target_name:
                bits.append(f"target=@{target_name}")
            elif target is not None:
                bits.append(f"target_user_id={target}")
            if target_post is not None:
                bits.append(f"target_post_id={target_post}")
            if actor_name:
                bits.append(f"actor=@{actor_name}")
            if actor_post is not None:
                bits.append(f"actor_post_id={actor_post}")
            if item["thread_root_id"] is not None:
                bits.append(f"thread_root_id={item['thread_root_id']}")
            if bits:
                prefix += " " + " ".join(bits)
            brief.append(prefix + ": " + shown)
            payload.append(
                {
                    "item_id": item["id"],
                    "item_type": item["item_type"],
                    "text": item["text"],
                    "text_humanized": humanized,
                    "score": row["score"],
                    "relevance": row["relevance"],
                    "recency": row["recency"],
                    "importance": row["importance"],
                    "round_id": item["round_id"],
                    "thread_root_id": item["thread_root_id"],
                    "other_user_id": item["other_user_id"],
                    "other_username": other_name,
                    "target_user_id": target,
                    "target_username": target_name,
                    "actor_user_id": actor,
                    "actor_username": actor_name,
                    "target_post_id": target_post,
                    "actor_post_id": actor_post,
                    "supporting_event_ids": row["supporting_event_ids"],
                }
            )
        memory_brief = "\n".join(brief).strip()
        if len(memory_brief) > max_chars:
            memory_brief = memory_brief[: max_chars - 3].rstrip() + "..."

        lexical_candidates.sort(
            key=lambda c: (float(c["score"] or 0.0), c.pop("_seq")), reverse=True
        )
        if has_embedding and counts["ready"] > 0:
            channel = "semantic"
        elif candidates:
            channel = "lexical"
        else:
            channel = "none"
        meta = {
            "candidate_count": len(candidates),
            "returned_k": len(top),
            "degraded_mode": not has_embedding,
            "embedding_degraded": not has_embedding,
            "no_ready_candidates": counts["ready"] <= 0,
            "normalization_applied": bool(
                query_normalized and query_normalized != query_text.lower().strip()
            ),
            "query_variants": variants,
            "fallback_channel_used": channel,
            "lexical_top_candidates": lexical_candidates[:5],
            "scoring": {
                "w_rel": W_REL,
                "w_rec": W_REC,
                "w_imp": W_IMP,
                "recency_half_life_rounds": float(half_life),
                "recency_lambda": float(decay),
            },
            "embedding_status_summary": {
                "ready": counts["ready"],
                "pending": counts["pending"],
                "failed": counts["failed"],
                "query_embedding_available": bool(has_embedding),
            },
        }
        return {
            "status": 200,
            "run_id": run_id,
            "items": payload,
            "memory_brief": memory_brief,
            "retrieval_meta": meta,
            "user_map": {str(k_): v for k_, v in user_map.items() if v},
        }

    def get_context(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        agent = _ident(data.get("agent_user_id"))
        if agent is None:
            raise _bad("agent_user_id required")
        other, root = _ident(data.get("other_user_id")), _ident(data.get("thread_root_id"))
        pair_limit = _int_or_none(data.get("pair_limit")) or 5
        pair_limit = 5 if pair_limit <= 0 else min(pair_limit, 20)
        if other is not None and self.config.extra.get("memory_reference_get_context_500"):
            # the reference calls .all() on a select() here and always answers 500 (reference-anomalies.md, DV-12)
            raise InvalidRequest("'Select' object has no attribute 'all'", 500)

        pair_rows = (
            self.repo.pair_events(run_id, agent, other, pair_limit) if other is not None else []
        )
        ids = {agent}
        if other is not None:
            ids.add(other)
        for ev in pair_rows:
            for key in ("actor_user_id", "target_user_id"):
                if ev[key] is not None:
                    ids.add(ev[key])
        user_map = self.repo.user_map(ids)
        other_name = normalize_username(user_map.get(other))

        social = None
        if other is not None:
            card = self.repo.social_card(run_id, agent, other)
            if card is not None:
                social = {
                    "affinity": card["affinity"],
                    "conflict": card["conflict"],
                    "humor": card["humor"],
                    "trust": card["trust"],
                    "last_relation_label": card["last_relation_label"],
                    "last_round_id": card["last_round_id"],
                    "last_thread_root_id": card["last_thread_root_id"],
                    "last_updated_round": card["last_updated_round"],
                    "event_count": card["event_count"],
                    "summary_text": card["summary_text"],
                    "evidence_tail": card["evidence_tail_json"],
                    "other_username": other_name,
                }
        thread = None
        if root is not None:
            card = self.repo.thread_card(run_id, agent, root)
            if card is not None:
                thread = {
                    "gist_text": card["gist_text"],
                    "my_role": card["my_role"],
                    "participants_top": card["participants_top_json"],
                    "entry_points": card["entry_points_json"],
                    "last_seen_round_id": card["last_seen_round_id"],
                }
        digest = self.repo.get_digest(run_id)
        digest_payload = None
        if digest is not None:
            digest_payload = {
                "round_id": digest["round_id"],
                "digest_text": digest["digest_text"],
                "top_topics": digest["top_topics_json"],
                "norms": digest["norms_json"],
                "memes": digest["memes_json"],
                "polarizing_issues": digest["polarizing_issues_json"],
            }
        recent = [
            {
                "round_id": ev["round_id"],
                "actor_user_id": ev["actor_user_id"],
                "actor_username": normalize_username(user_map.get(ev["actor_user_id"])),
                "target_user_id": ev["target_user_id"],
                "target_username": normalize_username(user_map.get(ev["target_user_id"])),
                "event_type": ev["event_type"],
                "relation_label": ev["relation_label"],
                "tone_label": ev["tone_label"],
                "thread_root_id": ev["thread_root_id"],
                "target_post_id": ev["target_post_id"],
                "salient_claim": ev["salient_claim"],
            }
            for ev in pair_rows
        ]
        return {
            "status": 200,
            "run_id": run_id,
            "user_map": {str(k): v for k, v in user_map.items() if v},
            "other_username": other_name,
            "social_card": social,
            "thread_card": thread,
            "community_digest": digest_payload,
            "recent_pair_events": recent,
        }

    def events_recent(self, data) -> Dict[str, Any]:
        data = _data(data)
        self._ensure()
        run_id = _run_id(data)
        try:
            limit = int(data.get("limit", 80))
        except Exception:
            limit = 80
        limit = 80 if limit <= 0 else min(limit, 200)
        events = [
            {
                "round_id": ev["round_id"],
                "actor_user_id": ev["actor_user_id"],
                "target_user_id": ev["target_user_id"],
                "event_type": ev["event_type"],
                "relation_label": ev["relation_label"],
                "tone_label": ev["tone_label"],
                "thread_root_id": ev["thread_root_id"],
                "target_post_id": ev["target_post_id"],
                "salient_claim": ev["salient_claim"],
                "importance": ev["importance"],
                "event_text": ev["event_text"],
            }
            for ev in self.repo.recent_events(run_id, limit)
        ]
        return {"status": 200, "run_id": run_id, "events": events}


class MemoryIndexer:
    """Background indexing of the embeddings: items ``pending`` become ``ready`` (vector) or ``failed``."""

    def __init__(self, repo, provider, logger):
        self.repo = repo
        self._provider = provider
        self.logger = logger
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def run_once(self, limit: int = 32) -> int:
        """One pass over the pending items; the number of items settled."""
        pending = self.repo.pending_items(limit)
        if not pending:
            return 0
        provider = self._provider()
        results = []
        valid = []
        for item in pending:
            if not (item["text"] or "").strip():
                results.append({"id": item["id"], "vector": None, "model": None})
            else:
                valid.append(item)
        vectors = provider.embed_texts([i["text"].strip() for i in valid]) if valid else []
        if valid and not vectors:
            vectors = [None] * len(valid)
        for item, vector in zip(valid, vectors):
            results.append({"id": item["id"], "vector": vector, "model": provider.model_name})
        self.repo.store_embeddings(results)
        return len(results)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.run_once() == 0:
                    self._stop.wait(1.5)
            except Exception as exc:  # noqa: BLE001 - the indexer must never die
                self.logger.warning("memory indexer: %s", exc)
                self._stop.wait(2.0)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="memory-embedding-indexer"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
