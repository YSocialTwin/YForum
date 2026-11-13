"""SQL implementation of the follow repository."""

from typing import Any, Dict, List, Optional

from sqlalchemy import select

from YForum.ids import new_id_for
from YForum.YServer.classes.models import Follow
from YForum.YServer.repositories.base_repository import FollowRepository
from YForum.YServer.repositories.sql_base import SQLRepository, row_dict


class SQLFollowRepository(SQLRepository, FollowRepository):
    def latest_edge(self, user_id: str, follower_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Follow)
                .where(Follow.user_id == user_id, Follow.follower_id == follower_id)
                .order_by(Follow.seq.desc())
            ).first()
            return row_dict(row) if row is not None else None

    def add_edge(self, values: Dict[str, Any]) -> str:
        edge_id = values.get("id") or new_id_for("follow")
        with self.session() as session:
            session.add(Follow(**{**values, "id": edge_id}))
        return edge_id

    def list_edges(self, user_id: str) -> List[Dict[str, Any]]:
        with self.session() as session:
            rows = session.scalars(
                select(Follow).where(Follow.user_id == user_id).order_by(Follow.seq)
            ).all()
            return [row_dict(row) for row in rows]
