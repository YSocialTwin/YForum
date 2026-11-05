# Provenance: adapted from YDating YDating/YGateway/offline.py (commit 7279981); the lock and the refusal while the server runs follow YServerReddit y_server/gateway/offline.py (commit efc237a).
# Changes: replaces the 501 stub of F1; the short-lived server is a ForumServerCore on the database of the experiment (no Ray, no federation gate: only the adapter that records the cross-posts); the operations are those of the forum gateway; identifiers of a short-lived server use a time-based epoch so they never repeat those of the run; names YDating -> YForum
"""Offline participation: a person plays while the forum server is not running.

The request is applied to the database of the experiment by a short-lived in-process server, with the very processors
the running server uses, under an exclusive file lock so that two requests never write at once. When the server is
running (marker ``ray_ready.temp``) the request is refused with 409: the person goes through the online gateway
instead. A post with ``crosspost_to`` is recorded exactly as online (table ``federation_crosspost``) and leaves at the
first barrier after the server starts again. The experiment acts in the round at which it stopped.

The rate limit is per process: one offline request is one process, so only the limits of one request (20 actions,
4000 characters) apply offline; the person needs access to the folder of the experiment to get here at all.
"""

import fcntl
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from .core import OPS, ForumHumanGateway, RateLimiter

LOCK_FILE = "human_gateway.lock"
RUNNING_MARKER = "ray_ready.temp"
OFFLINE_OPS = OPS


def server_running(folder: Path) -> bool:
    return (Path(folder) / RUNNING_MARKER).exists()


def core_call(core) -> Callable[..., Any]:
    """``call`` of the gateway over a server core in this process (the same methods the Ray actor serves)."""

    def call(method: str, *args: Any) -> Any:
        return getattr(core, method)(*args)

    return call


def _fresh_ids(core) -> None:
    """Identifiers of a short-lived server must not repeat those of the run (same seed, same round count)."""
    from YForum import ids

    ids.configure(getattr(core, "seed", 0), int(time.time() * 1000))


def handle_offline(
    folder,
    op: str,
    body: Dict[str, Any],
    core_factory: Callable[[Path], Any],
    running: Optional[Callable[[], bool]] = None,
    limits: Optional[Dict[str, Any]] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Apply one request to the database of ``folder``; ``core_factory(folder)`` builds the server core."""
    folder = Path(folder)
    if op not in OFFLINE_OPS:
        return 409, {"ok": False, "error": "not available while the server is stopped"}
    if not isinstance(body, dict):
        return 400, {"ok": False, "error": "invalid request"}
    if running() if running is not None else server_running(folder):
        return 409, {"ok": False, "error": "the server is running"}
    limits = limits or {}
    with open(folder / LOCK_FILE, "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        core = None
        try:
            core = core_factory(folder)
            _fresh_ids(core)
            gateway = ForumHumanGateway(
                core_call(core),
                RateLimiter(
                    burst=limits.get("burst", 10),
                    per_second=limits.get("requests_per_minute", 120) / 60.0,
                ),
                max_text=limits.get("max_text_chars", 4000),
                max_actions=limits.get("max_actions_per_request", 20),
            )
            return gateway.handle(op, body)
        finally:
            if core is not None:
                try:
                    core.engine.dispose()
                except Exception:  # noqa: BLE001
                    pass
            fcntl.flock(lock, fcntl.LOCK_UN)
