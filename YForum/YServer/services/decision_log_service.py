# Provenance: adapted from YServerReddit y_server/routes/content_management.py (commit efc237a).
# Changes: log_agent_decision as a service method; the body is any JSON (a non-object is wrapped as {"value": ...}); the reserved keys of the server metrics (path, duration, day, hour, time) are removed as in the reference; the record goes to the logger of the service
"""``/log/agent_decision``: structured log lines that explain why an agent replied, voted or chose a target (F9)."""

import logging
from typing import Any, Dict

RESERVED_KEYS = ("path", "duration", "day", "hour", "time")


class DecisionLogService:
    def __init__(self, services):
        self.logger = getattr(services, "decision_logger", None) or logging.getLogger(
            "YForum.agent_decision"
        )

    def log_agent_decision(self, data: Any) -> Dict[str, Any]:
        if not isinstance(data, dict):
            data = {"value": str(data)}
        data = {k: v for k, v in data.items() if k not in RESERVED_KEYS}
        try:
            self.logger.info("agent_decision", extra=data)
        except Exception:  # never break the simulation because logging failed
            pass
        return {"status": 200}
