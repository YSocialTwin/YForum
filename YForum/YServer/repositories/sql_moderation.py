"""SQL implementations of the report and system message repositories."""

from typing import Any, Dict, List, Optional

from sqlalchemy import select

from YForum.ids import new_id_for
from YForum.YServer.classes.models import Reported, Round, SysMessage
from YForum.YServer.repositories.base_repository import ReportRepository, SystemMessageRepository
from YForum.YServer.repositories.sql_base import SQLRepository
from YForum.YServer.services.common import round_seq


class SQLReportRepository(SQLRepository, ReportRepository):
    def add_report(self, values: Dict[str, Any]) -> str:
        report_id = values.get("id") or new_id_for("reported")
        with self.session() as session:
            session.add(Reported(**{**values, "id": report_id}))
        return report_id


class SQLSystemMessageRepository(SQLRepository, SystemMessageRepository):
    def get_system_messages(self, to_uid: str) -> List[Dict[str, Any]]:
        with self.session() as session:
            messages = session.scalars(select(SysMessage).where(SysMessage.to_uid == to_uid)).all()
            found = [
                {
                    "id": m.id,
                    "type": m.type,
                    "message": m.message,
                    "to_uid": m.to_uid,
                    "from_round": m.from_round,
                    "duration": m.duration,
                    "from_round_seq": round_seq(session, m.from_round),
                }
                for m in messages
            ]
        # sys_messages has no seq: oldest start round first, then id, so the order is stable
        return sorted(
            found, key=lambda m: (m["from_round_seq"] is None, m["from_round_seq"] or 0, m["id"])
        )

    def latest_round_seq(self) -> Optional[int]:
        with self.session() as session:
            return session.scalar(select(Round.seq).order_by(Round.seq.desc()))

    def resolve_round_seq(self, round_id: Optional[str]) -> Optional[int]:
        with self.session() as session:
            return round_seq(session, round_id)
