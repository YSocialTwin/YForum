"""SQL implementation of the report repository."""

from typing import Any, Dict

from YForum.ids import new_id_for
from YForum.YServer.classes.models import Reported
from YForum.YServer.repositories.base_repository import ReportRepository
from YForum.YServer.repositories.sql_base import SQLRepository


class SQLReportRepository(SQLRepository, ReportRepository):
    def add_report(self, values: Dict[str, Any]) -> str:
        report_id = values.get("id") or new_id_for("reported")
        with self.session() as session:
            session.add(Reported(**{**values, "id": report_id}))
        return report_id
