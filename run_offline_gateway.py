# Provenance: adapted from YDating run_offline_gateway.py (commit 7279981).
# Changes: replaces the 501 stub of F1; the short-lived server is a ForumServerCore without the federation gate (only the adapter that records the cross-posts) and never resets the database (reset_db is dropped); names YDating -> YForum
"""Offline entry of a person: one JSON request on stdin, one JSON answer on stdout.

Usage: python run_offline_gateway.py <experiment_folder>   (stdin: {"op": ..., "body": {...}})

Works only while the server is stopped (see ``YForum/YGateway/offline.py``): the same operations and
actions as the online gateway, applied to the experiment database under a file lock.
Exit code 2 when the request or the configuration is invalid, 0 otherwise.
"""

import json
import sys
from pathlib import Path

from run_server import build_server_simulation_config
from YForum.config_validation import ConfigError, load_config
from YForum.YGateway.offline import handle_offline
from YForum.YServer.server import ForumServerCore


def core_factory(folder: Path) -> ForumServerCore:
    config = load_config(folder / "server_config.json", "config/server_config")
    db_config = json.loads(json.dumps(config["database"]))
    if db_config["type"] == "postgresql":
        pg = db_config["postgresql"]
        pg["database"] = f"{pg['database']}_{config['server_name']}"
    sim = build_server_simulation_config(config)
    sim.pop("reset_db", None)  # a request of a person never clears the experiment
    sim["logging"] = {"enable_actor_log": False, "enable_request_log": False}
    sim["offline"] = True  # no federation gate: only the adapter that records the cross-posts
    return ForumServerCore(
        db_config, str(folder), 1, config["server_name"], config["timeout_seconds"], sim
    )


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    folder = Path(argv[0]).resolve()
    try:
        request = json.loads(sys.stdin.read() or "{}")
        config = load_config(folder / "server_config.json", "config/server_config")
    except (json.JSONDecodeError, ConfigError, OSError):
        print(json.dumps({"ok": False, "status": 400, "error": "invalid request or configuration"}))
        return 2
    if not isinstance(request, dict):
        print(json.dumps({"ok": False, "status": 400, "error": "invalid request or configuration"}))
        return 2
    if not config["human"]["enabled"]:
        print(json.dumps({"ok": False, "status": 403, "error": "human participation is disabled"}))
        return 0
    status, body = handle_offline(
        folder,
        str(request.get("op", "")),
        request.get("body") or {},
        core_factory,
        limits=config["human"]["limits"],
    )
    print(json.dumps({**body, "status": status}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
