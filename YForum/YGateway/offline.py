"""Offline entry of a person (arrives with F11).

F1 reserves the operation: every request is answered 501 (not implemented), so that the command line contract of
``run_offline_gateway.py`` (one JSON request on stdin, one JSON answer on stdout) already exists.
"""

from typing import Any, Dict, Tuple

NOT_IMPLEMENTED = 501


def handle_offline(
    folder, op: str, body: Dict[str, Any], core_factory=None
) -> Tuple[int, Dict[str, Any]]:
    """Answer an offline request; no operation exists before the human-participant phase."""
    return NOT_IMPLEMENTED, {
        "ok": False,
        "error": f"operation {op!r} is not implemented: human participation arrives with F11",
    }
