"""Report service: moderation reports of posts and comments (``/report``).

Only the two report types of the reference are accepted (``offensive`` and ``toxic``, case and surrounding spaces
ignored). A wrong type or an unknown user or post is answered in the body with HTTP 200, as the reference does:
``{"error": "invalid report type", "status": 400}`` and ``{"status": 404}``.
"""

from typing import Any, Dict

from YForum.YServer.services.common import is_id, require_id, require_key

REPORT_TYPES = {"offensive", "toxic"}


class ReportService:
    def __init__(self, services):
        self.repo = services.report_repo
        self.users = services.user_repo
        self.posts = services.post_repo

    def report_post(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/report``: ``{"status": 200, "report_id": id}`` or an error body."""
        account_id = require_key(data, "user_id")
        post_id = require_key(data, "post_id")
        report_type = str(require_key(data, "type")).strip().lower()
        tid = require_id(require_key(data, "tid"), "tid")
        if report_type not in REPORT_TYPES:
            return {"status": 400, "error": "invalid report type"}
        user = self.users.get_user(account_id) if is_id(account_id) else None
        post = self.posts.get_post(post_id) if is_id(post_id) else None
        if user is None or post is None:
            return {"status": 404}
        report_id = self.repo.add_report(
            dict(
                type=report_type,
                to_uid=post["user_id"],
                to_post=post["id"],
                from_uid=user["id"],
                tid=tid,
            )
        )
        return {"status": 200, "report_id": report_id}
