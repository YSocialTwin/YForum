# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/report_processor.py (commit 2fc1721).
# Changes: the report is written by ReportService (types offensive and toxic as in the reference); REPORT_TOXIC and REPORT_OFFENSIVE are accepted as report types; the id of the report is returned
"""Report processor: an agent reports a post or comment as toxic or offensive."""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)


class ReportProcessor(BaseActionProcessor):
    action_type = "REPORT"

    def validate(self, action) -> bool:
        return bool(action.payload.get("post_id"))

    def process(self, action, context: ActionContext) -> ActionResult:
        report_type = str(action.payload.get("type") or action.payload.get("report_type") or "")
        if action.action_type in ("REPORT_TOXIC", "REPORT_OFFENSIVE"):
            report_type = action.action_type.split("_", 1)[1].lower()
        return self.run(
            action,
            context,
            lambda: self.services.report_service.report_post(
                {
                    "user_id": action.agent_id,
                    "post_id": action.payload.get("post_id"),
                    "type": report_type,
                    "tid": context.current_round_id,
                }
            ),
            "report_id",
        )
