# Provenance: adapted from YDating run_offline_gateway.py (commit 7279981).
# Changes: stub (answers 501): the operations arrive with the human-participant phase (F11); names YDating -> YForum
"""Offline entry of a person: one JSON request on stdin, one JSON answer on stdout.

Usage: python run_offline_gateway.py <experiment_folder>   (stdin: {"op": ..., "body": {...}})

F1 stub: the request and the configuration are validated and the answer is always 501 (not implemented).
Exit code 2 when the request or the configuration is invalid, 0 otherwise.
"""

import json
import sys
from pathlib import Path

from YForum.config_validation import ConfigError, load_config
from YForum.YGateway.offline import handle_offline


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    folder = Path(argv[0]).resolve()
    try:
        request = json.loads(sys.stdin.read() or "{}")
        load_config(folder / "server_config.json", "config/server_config")
    except (json.JSONDecodeError, ConfigError, OSError):
        print(json.dumps({"ok": False, "status": 400, "error": "invalid request or configuration"}))
        return 2
    if not isinstance(request, dict):
        print(json.dumps({"ok": False, "status": 400, "error": "invalid request or configuration"}))
        return 2
    status, body = handle_offline(folder, str(request.get("op", "")), request.get("body") or {})
    print(json.dumps({**body, "status": status}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
