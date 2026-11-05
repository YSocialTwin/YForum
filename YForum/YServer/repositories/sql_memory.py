"""SQL repository of the run-scoped agent memory (F9): the five ``memory_*`` tables.

The routes of the reference do their reads and writes in one transaction; every method here is one transaction too.
Round columns hold round numbers (the client sends the clock of the simulation), the other identifiers are UUID strings.
"""

import json
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import and_, delete, desc, func, or_, select

from YForum.ids import new_id_for
from YForum.YServer.classes.models import (
    MemoryCommunityDigest,
    MemoryInteractionEvent,
    MemoryItem,
    MemorySocialCard,
    MemoryThreadCard,
    User_mgmt,
)
from YForum.YServer.repositories.sql_base import SQLRepository, row_dict

SOCIAL_FLOATS = ("affinity", "conflict", "humor", "trust")
SOCIAL_INTS = ("last_round_id", "last_thread_root_id", "last_updated_round", "event_count")


class SQLMemoryRepository(SQLRepository):
    # ---- reset --------------------------------------------------------------------------------------------------------

    def reset(self, run_id: str) -> None:
        with self.session() as s:
            for model in (
                MemoryInteractionEvent,
                MemoryItem,
                MemorySocialCard,
                MemoryThreadCard,
                MemoryCommunityDigest,
            ):
                s.execute(delete(model).where(model.run_id == run_id))

    # ---- events -------------------------------------------------------------------------------------------------------

    def latest_digest_polarizing(self, run_id: str) -> Optional[str]:
        with self.session() as s:
            digest = s.scalars(
                select(MemoryCommunityDigest)
                .where(MemoryCommunityDigest.run_id == run_id)
                .order_by(desc(MemoryCommunityDigest.seq))
            ).first()
            return digest.polarizing_issues_json if digest is not None else None

    def add_event(
        self, event: Dict[str, Any], cold_start_window: int, embedder=None
    ) -> Dict[str, Any]:
        """The event row, its memory item (``pending`` embedding) and the cold-start policy, in one transaction."""
        run_id, actor = event["run_id"], event["actor_user_id"]
        with self.session() as s:
            ev = MemoryInteractionEvent(
                id=new_id_for("memory_interaction_events"),
                last_accessed_round=event["round_id"],
                access_count=0,
                **event,
            )
            s.add(ev)
            s.flush()
            count = s.scalar(
                select(func.count())
                .select_from(MemoryInteractionEvent)
                .where(
                    MemoryInteractionEvent.run_id == run_id,
                    MemoryInteractionEvent.actor_user_id == actor,
                )
            )
            is_cold = int(count) <= int(cold_start_window)
            decay_level = max(0, int(count) - int(cold_start_window))
            metadata = {
                "event_type": event["event_type"],
                "actor_user_id": actor,
                "relation_label": event["relation_label"],
                "tone_label": event["tone_label"],
                "target_user_id": event["target_user_id"],
                "thread_root_id": event["thread_root_id"],
                "target_post_id": event["target_post_id"],
                "actor_post_id": event["actor_post_id"],
                "salient_claim": event["salient_claim"],
                "interaction_event_count": int(count),
                "cold_start_window": int(cold_start_window),
                "cold_start_imprinted": bool(is_cold),
                "cold_start_decay_level": int(decay_level),
            }
            item = MemoryItem(
                id=new_id_for("memory_items"),
                run_id=run_id,
                agent_user_id=actor,
                item_type="event",
                text=(event["event_text"] or "")[:4000],
                metadata_json=json.dumps(metadata),
                source_event_id=ev.id,
                thread_root_id=event["thread_root_id"],
                other_user_id=event["target_user_id"],
                topic_tags_json=event["topics_json"],
                round_id=event["round_id"],
                importance=event["importance"],
                recency_anchor_round=event["round_id"],
                last_accessed_round=event["round_id"],
                access_count=0,
                embedding_status="pending",
            )
            s.add(item)
            s.flush()
            agent_item_count = s.scalar(
                select(func.count())
                .select_from(MemoryItem)
                .where(MemoryItem.run_id == run_id, MemoryItem.agent_user_id == actor)
            )
            cap = None
            if is_cold:
                item.importance = max(item.importance or 0.0, 0.70)
            elif decay_level > 0:
                cap = max(0.25, 0.70 - (0.08 * decay_level))
                imprinted = s.scalars(
                    select(MemoryItem)
                    .where(
                        MemoryItem.run_id == run_id,
                        MemoryItem.agent_user_id == actor,
                        MemoryItem.item_type == "event",
                    )
                    .order_by(MemoryItem.seq)
                    .limit(int(cold_start_window))
                ).all()
                for row in imprinted:
                    try:
                        current = float(row.importance or 0.0)
                    except Exception:
                        continue
                    row.importance = max(0.0, min(1.0, min(current, cap)))
            if is_cold and embedder is not None and embedder.available:
                try:
                    vec = embedder.embed_text(item.text)
                    if vec:
                        item.embedding_json = json.dumps(vec)
                        item.embedding_dim = len(vec)
                        item.embedding_model = embedder.model_name
                        item.embedding_status = "ready"
                except Exception:
                    pass  # the indexer will do it
            return {
                "event_id": ev.id,
                "memory_item_id": item.id,
                "cold_start": is_cold,
                "cold_start_window": int(cold_start_window),
                "cold_start_decay_level": int(decay_level),
                "cold_start_importance_cap": float(cap) if cap is not None else None,
                "interaction_event_count": int(count),
                "agent_item_count": agent_item_count,
            }

    # ---- cards and digest -----------------------------------------------------------------------------------------------

    def upsert_social(self, run_id: str, agent: str, other: str, fields: Dict[str, Any]) -> None:
        with self.session() as s:
            card = s.scalars(
                select(MemorySocialCard).where(
                    MemorySocialCard.run_id == run_id,
                    MemorySocialCard.agent_user_id == agent,
                    MemorySocialCard.other_user_id == other,
                )
            ).first()
            if card is None:
                card = MemorySocialCard(
                    id=new_id_for("memory_social_cards"),
                    run_id=run_id,
                    agent_user_id=agent,
                    other_user_id=other,
                    affinity=0.0,
                    conflict=0.0,
                    humor=0.0,
                    trust=0.0,
                    event_count=0,
                )
                s.add(card)
            for key, value in fields.items():
                setattr(card, key, value)

    def upsert_thread(self, run_id: str, agent: str, root: str, fields: Dict[str, Any]) -> None:
        with self.session() as s:
            card = s.scalars(
                select(MemoryThreadCard).where(
                    MemoryThreadCard.run_id == run_id,
                    MemoryThreadCard.agent_user_id == agent,
                    MemoryThreadCard.thread_root_id == root,
                )
            ).first()
            if card is None:
                card = MemoryThreadCard(
                    id=new_id_for("memory_thread_cards"),
                    run_id=run_id,
                    agent_user_id=agent,
                    thread_root_id=root,
                )
                s.add(card)
            for key, value in fields.items():
                setattr(card, key, value)

    def get_digest(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as s:
            digest = s.scalars(
                select(MemoryCommunityDigest)
                .where(MemoryCommunityDigest.run_id == run_id)
                .order_by(desc(MemoryCommunityDigest.seq))
            ).first()
            return row_dict(digest) if digest is not None else None

    def update_digest(self, run_id: str, round_id: Optional[int], fields: Dict[str, Any]) -> None:
        with self.session() as s:
            digest = s.scalars(
                select(MemoryCommunityDigest)
                .where(MemoryCommunityDigest.run_id == run_id)
                .order_by(desc(MemoryCommunityDigest.seq))
            ).first()
            if digest is None:
                digest = MemoryCommunityDigest(
                    id=new_id_for("memory_community_digests"), run_id=run_id
                )
                s.add(digest)
            digest.round_id = round_id
            for key, value in fields.items():
                setattr(digest, key, value)

    def social_card(self, run_id: str, agent: str, other: str) -> Optional[Dict[str, Any]]:
        with self.session() as s:
            card = s.scalars(
                select(MemorySocialCard).where(
                    MemorySocialCard.run_id == run_id,
                    MemorySocialCard.agent_user_id == agent,
                    MemorySocialCard.other_user_id == other,
                )
            ).first()
            return row_dict(card) if card is not None else None

    def thread_card(self, run_id: str, agent: str, root: str) -> Optional[Dict[str, Any]]:
        with self.session() as s:
            card = s.scalars(
                select(MemoryThreadCard).where(
                    MemoryThreadCard.run_id == run_id,
                    MemoryThreadCard.agent_user_id == agent,
                    MemoryThreadCard.thread_root_id == root,
                )
            ).first()
            return row_dict(card) if card is not None else None

    # ---- items ----------------------------------------------------------------------------------------------------------

    def upsert_item(
        self, item_id: Optional[str], run_id: str, agent: str, values: Dict[str, Any], embedder=None
    ) -> Dict[str, Any]:
        force_sync = values.pop("force_sync_embedding", False)
        with self.session() as s:
            item = None
            if item_id is not None:
                item = s.scalars(
                    select(MemoryItem).where(
                        MemoryItem.id == item_id,
                        MemoryItem.run_id == run_id,
                        MemoryItem.agent_user_id == agent,
                    )
                ).first()
            if item is None:
                item = MemoryItem(
                    id=new_id_for("memory_items"),
                    run_id=run_id,
                    agent_user_id=agent,
                    item_type=values["item_type"],
                    text=values["text"],
                )
                s.add(item)
            for key, value in values.items():
                setattr(item, key, value)
            if (
                force_sync
                and item.embedding_status == "pending"
                and embedder is not None
                and embedder.available
            ):
                try:
                    vec = embedder.embed_text(item.text)
                    if vec:
                        item.embedding_json = json.dumps(vec)
                        item.embedding_dim = len(vec)
                        item.embedding_model = embedder.model_name
                        item.embedding_status = "ready"
                except Exception:
                    pass
            s.flush()
            return {"id": item.id, "embedding_status": item.embedding_status}

    def search_candidates(
        self,
        run_id: str,
        agent: str,
        types: List[str],
        other: Optional[str],
        root: Optional[str],
        current_round: Optional[int],
        time_window: Optional[int],
    ):
        """``(candidates, current_round)``: up to 300 items, latest round first; the round is the agent's latest
        when the request has none."""
        with self.session() as s:
            q = select(MemoryItem).where(
                MemoryItem.run_id == run_id,
                MemoryItem.agent_user_id == agent,
                MemoryItem.item_type.in_(types),
            )
            if other is not None:
                q = q.where(MemoryItem.other_user_id == other)
            if root is not None:
                q = q.where(MemoryItem.thread_root_id == root)
            if current_round is None:
                latest = s.scalars(
                    select(MemoryItem)
                    .where(MemoryItem.run_id == run_id, MemoryItem.agent_user_id == agent)
                    .order_by(desc(MemoryItem.round_id), desc(MemoryItem.seq))
                ).first()
                if latest is not None and latest.round_id is not None:
                    current_round = int(latest.round_id)
            if time_window is not None and time_window > 0 and current_round is not None:
                q = q.where(
                    or_(
                        MemoryItem.round_id.is_(None),
                        MemoryItem.round_id >= int(current_round) - int(time_window),
                    )
                )
            rows = s.scalars(
                q.order_by(desc(MemoryItem.round_id), desc(MemoryItem.seq)).limit(300)
            ).all()
            return [dict(row_dict(r), seq=r.seq) for r in rows], current_round

    def touch(self, item_ids: Iterable[str], current_round: Optional[int]) -> None:
        ids = list(item_ids)
        if not ids:
            return
        with self.session() as s:
            for row in s.scalars(select(MemoryItem).where(MemoryItem.id.in_(ids))).all():
                try:
                    row.access_count = int(row.access_count or 0) + 1
                except Exception:
                    row.access_count = 1
                if current_round is not None:
                    row.last_accessed_round = int(current_round)

    # ---- context and events ---------------------------------------------------------------------------------------------

    def user_map(self, user_ids: Iterable[str]) -> Dict[str, str]:
        ids = sorted({str(u) for u in user_ids if u})
        if not ids:
            return {}
        with self.session() as s:
            rows = s.scalars(select(User_mgmt).where(User_mgmt.id.in_(ids))).all()
            out = {}
            for row in rows:
                name = str(row.username or "").strip().lstrip("@")
                if name:
                    out[str(row.id)] = name
            return out

    def pair_events(self, run_id: str, a: str, b: str, limit: int) -> List[Dict[str, Any]]:
        E = MemoryInteractionEvent
        with self.session() as s:
            rows = s.scalars(
                select(E)
                .where(E.run_id == run_id)
                .where(
                    or_(
                        and_(E.actor_user_id == a, E.target_user_id == b),
                        and_(E.actor_user_id == b, E.target_user_id == a),
                    )
                )
                .order_by(desc(E.seq))
                .limit(limit)
            ).all()
            return [row_dict(r) for r in rows][::-1]

    def recent_events(self, run_id: str, limit: int) -> List[Dict[str, Any]]:
        E = MemoryInteractionEvent
        with self.session() as s:
            rows = s.scalars(
                select(E).where(E.run_id == run_id).order_by(desc(E.seq)).limit(limit)
            ).all()
            return [row_dict(r) for r in rows][::-1]

    # ---- embedding indexer ----------------------------------------------------------------------------------------------

    def pending_items(self, limit: int = 32) -> List[Dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(
                select(MemoryItem)
                .where(MemoryItem.embedding_status == "pending")
                .order_by(MemoryItem.seq)
                .limit(limit)
            ).all()
            return [{"id": r.id, "text": r.text} for r in rows]

    def store_embeddings(self, results: List[Dict[str, Any]]) -> None:
        """``[{"id", "vector" | None, "model"}]``: ``ready`` with the vector, ``failed`` without."""
        with self.session() as s:
            for result in results:
                row = s.get(MemoryItem, result["id"])
                if row is None:
                    continue
                vec = result.get("vector")
                if isinstance(vec, list) and vec:
                    row.embedding_json = json.dumps(vec)
                    row.embedding_dim = len(vec)
                    row.embedding_model = result.get("model")
                    row.embedding_status = "ready"
                else:
                    row.embedding_status = "failed"
