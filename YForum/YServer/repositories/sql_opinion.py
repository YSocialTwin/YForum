"""SQL repositories of the opinions of the agents, their custom features and the stress/reward rows (F8).

Round arithmetic is in round numbers (``rounds.seq``, Q-20): "the latest opinion" is the one of the highest round (ties:
the last written), and the stress/reward window is measured in rounds. A round id the table does not know counts as the
integer the legacy id was built from (``services.common.round_seq``), or 0.
"""

from typing import Any, Dict, Iterable, List, Optional, Set

from sqlalchemy import delete, select

from YForum.ids import new_id_for, new_ids_for
from YForum.YServer.classes.models import (
    Agent_Custom_Feature,
    Agent_Opinion,
    Follow,
    Interests,
    Round,
    StressReward,
    User_mgmt,
)
from YForum.YServer.repositories.sql_base import SQLRepository
from YForum.YServer.services.common import round_seq


class SQLOpinionRepository(SQLRepository):
    def _seqs(self, session, round_ids: Iterable[str]) -> Dict[str, int]:
        return {rid: (round_seq(session, rid) or 0) for rid in set(round_ids)}

    def interest_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Interests).where(Interests.interest == name).order_by(Interests.seq)
            ).first()
            return {"iid": row.iid, "interest": row.interest} if row is not None else None

    def interest_by_id(self, iid: str) -> Optional[str]:
        """Name of the interest with this id, ``None`` when there is none."""
        with self.session() as session:
            row = session.get(Interests, str(iid))
            return row.interest if row is not None else None

    def latest_opinion_rows(self, agent_id: str, topic_id: str) -> List[Dict[str, Any]]:
        """The rows of the latest round of the agent on the topic, oldest write first."""
        with self.session() as session:
            rows = session.scalars(
                select(Agent_Opinion)
                .where(
                    Agent_Opinion.agent_id == str(agent_id), Agent_Opinion.topic_id == str(topic_id)
                )
                .order_by(Agent_Opinion.seq)
            ).all()
            if not rows:
                return []
            seqs = self._seqs(session, (r.tid for r in rows))
            top = max(seqs[r.tid] for r in rows)
            return [
                {"opinion": float(r.opinion), "stubborn": int(r.stubborn or 0), "tid": r.tid}
                for r in rows
                if seqs[r.tid] == top
            ]

    def latest_opinions_of(self, agent_id: str) -> Dict[str, List[Dict[str, Any]]]:
        """Per topic id, the rows of the latest round of the agent (oldest write first)."""
        with self.session() as session:
            rows = session.scalars(
                select(Agent_Opinion)
                .where(Agent_Opinion.agent_id == str(agent_id))
                .order_by(Agent_Opinion.seq)
            ).all()
            seqs = self._seqs(session, (r.tid for r in rows))
            top: Dict[str, int] = {}
            for r in rows:
                top[r.topic_id] = max(top.get(r.topic_id, -1), seqs[r.tid])
            out: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                if seqs[r.tid] == top[r.topic_id]:
                    out.setdefault(r.topic_id, []).append({"opinion": float(r.opinion)})
            return out

    def followees(self, user_id: str) -> List[str]:
        """The ids the reference's ``/get_users_opinions`` reads: ``follower_id`` of the ``follow`` rows of ``user_id``."""
        with self.session() as session:
            return [
                r[0]
                for r in session.execute(
                    select(Follow.follower_id)
                    .where(Follow.user_id == str(user_id), Follow.action == "follow")
                    .order_by(Follow.seq)
                ).all()
            ]

    def latest_opinions_on(self, topic_id: str, agent_ids: List[str]) -> List[float]:
        """The opinions of the latest round of each agent on the topic (every row of that round), agent by agent."""
        out: List[float] = []
        with self.session() as session:
            for agent_id in dict.fromkeys(agent_ids):
                rows = session.scalars(
                    select(Agent_Opinion)
                    .where(
                        Agent_Opinion.agent_id == str(agent_id),
                        Agent_Opinion.topic_id == str(topic_id),
                    )
                    .order_by(Agent_Opinion.seq)
                ).all()
                if not rows:
                    continue
                seqs = self._seqs(session, (r.tid for r in rows))
                top = max(seqs[r.tid] for r in rows)
                out.extend(float(r.opinion) for r in rows if seqs[r.tid] == top)
        return out

    def add_opinions(self, rows: List[Dict[str, Any]]) -> int:
        with self.session() as session:
            for row_id, values in zip(new_ids_for("agent_opinion", len(rows)), rows):
                session.add(Agent_Opinion(id=row_id, **values))
        return len(rows)

    # ---- custom features -------------------------------------------------------------------------------------------

    def user_exists(self, user_id: str) -> bool:
        with self.session() as session:
            return session.get(User_mgmt, str(user_id)) is not None

    def replace_custom_features(self, user_id: str, features: List[Dict[str, str]]) -> None:
        with self.session() as session:
            session.execute(
                delete(Agent_Custom_Feature).where(Agent_Custom_Feature.user_id == str(user_id))
            )
            for row_id, feature in zip(
                new_ids_for("agent_custom_features", len(features)), features
            ):
                session.add(Agent_Custom_Feature(id=row_id, user_id=str(user_id), **feature))

    def custom_features(self, user_id: str) -> List[Dict[str, Any]]:
        with self.session() as session:
            rows = session.scalars(
                select(Agent_Custom_Feature).where(Agent_Custom_Feature.user_id == str(user_id))
            ).all()
            return [{"feature_type": r.feature_type, "key": r.key, "value": r.value} for r in rows]


class SQLStressRewardRepository(SQLRepository):
    def round_number(self, round_id: str) -> Optional[int]:
        with self.session() as session:
            return round_seq(session, round_id)

    def aggregate_before(
        self, user_id: str, variable: str, end_seq: int
    ) -> Optional[Dict[str, Any]]:
        """The latest aggregate of the variable in a round before ``end_seq`` (value and round number)."""
        with self.session() as session:
            rows = session.execute(
                select(StressReward.value, Round.seq)
                .join(Round, StressReward.tid == Round.id)
                .where(
                    StressReward.uid == str(user_id),
                    StressReward.variable == variable,
                    StressReward.type == "aggregate",
                    Round.seq < end_seq,
                )
                .order_by(Round.seq.desc())
            ).first()
            return {"value": float(rows[0]), "seq": int(rows[1])} if rows else None

    def variation_sum(self, user_id: str, variable: str, after_seq: int, upto_seq: int) -> float:
        with self.session() as session:
            rows = session.execute(
                select(StressReward.value)
                .join(Round, StressReward.tid == Round.id)
                .where(
                    StressReward.uid == str(user_id),
                    StressReward.variable == variable,
                    StressReward.type == "variation",
                    Round.seq > after_seq,
                    Round.seq <= upto_seq,
                )
            ).all()
            return float(sum(float(r[0]) for r in rows))

    def store_aggregates(self, user_id: str, round_id: str, values: Dict[str, float]) -> None:
        """Write (or update) the aggregate of each variable at the round."""
        with self.session() as session:
            for variable, value in values.items():
                row = session.scalars(
                    select(StressReward).where(
                        StressReward.uid == str(user_id),
                        StressReward.variable == variable,
                        StressReward.type == "aggregate",
                        StressReward.tid == str(round_id),
                    )
                ).first()
                if row is None:
                    session.add(
                        StressReward(
                            id=new_id_for("stress_reward"),
                            uid=str(user_id),
                            variable=variable,
                            value=value,
                            type="aggregate",
                            action=None,
                            tid=str(round_id),
                        )
                    )
                else:
                    row.value = value

    def add_variations(
        self, user_id: str, round_id: str, action: Optional[str], rows: List[Dict[str, Any]]
    ) -> int:
        with self.session() as session:
            for row_id, row in zip(new_ids_for("stress_reward", len(rows)), rows):
                session.add(
                    StressReward(
                        id=row_id,
                        uid=str(user_id),
                        variable=row["variable"],
                        value=row["value"],
                        type="variation",
                        action=action,
                        tid=str(round_id),
                    )
                )
        return len(rows)

    def users_left(self) -> Set[str]:
        with self.session() as session:
            return {
                r[0]
                for r in session.execute(
                    select(User_mgmt.id).where(User_mgmt.left_on.isnot(None))
                ).all()
            }
