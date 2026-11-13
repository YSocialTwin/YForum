# Provenance: adapted from YDating YDating/cli/validate.py (commit 7279981).
# Changes: population, prompt and recommender checks removed (they arrive with F5, F6 and F4); consistency check of the slots per day added; names YDating -> YForum
"""Offline validation of an experiment folder (no Ray, no database, no LLM).

``python -m YForum.cli.validate --config <folder> [--client-config <file>] [--json]``

Checks the server configuration and, when present (or named), the client configuration against their schemas,
and that the two agree on the number of slots per day. Exit code 0 when everything is valid, 2 otherwise; with
``--json`` the result is ``{"valid": bool, "errors": [{"check", "message"}]}`` on standard output.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from YForum.config_validation import ConfigError, load_config


def _err(errors: List[Dict[str, str]], check: str, message: str) -> None:
    errors.append({"check": check, "message": message})


def validate_folder(config_dir, client_config: Optional[str] = None) -> Dict[str, Any]:
    """Run every offline check; never raises for an invalid configuration."""
    root = Path(config_dir)
    errors: List[Dict[str, str]] = []
    if not root.is_dir():
        _err(errors, "folder", f"{root} is not a directory")
        return {"valid": False, "errors": errors}

    server = None
    server_path = root / "server_config.json"
    if not server_path.exists():
        _err(errors, "server_config", f"{server_path.name} not found")
    else:
        try:
            server = load_config(server_path, "config/server_config")
        except ConfigError as exc:
            for problem in exc.problems:
                _err(errors, "server_config", problem)

    client = None
    client_path = Path(client_config) if client_config else root / "client_config.json"
    if not client_path.is_absolute():
        client_path = root / client_path
    if not client_path.exists():
        # a folder validated before any client exists (server start) has no client file yet
        if client_config:
            _err(errors, "client_config", f"{client_path.name} not found")
    else:
        try:
            client = load_config(client_path, "config/client_config")
        except ConfigError as exc:
            for problem in exc.problems:
                _err(errors, "client_config", problem)

    if server is not None and client is not None:
        server_slots = server["simulation"]["num_slots_per_day"]
        if client["num_slots_per_day"] != server_slots:
            _err(
                errors,
                "consistency",
                f"num_slots_per_day is {client['num_slots_per_day']} in the client "
                f"and {server_slots} in the server",
            )
    return {"valid": not errors, "errors": errors}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline validation of a YForum experiment")
    parser.add_argument("--config", required=True, help="Experiment folder")
    parser.add_argument("--client-config", default=None, help="Client configuration file")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    args = parser.parse_args(argv)
    result = validate_folder(args.config, args.client_config)
    if args.json:
        print(json.dumps(result))
    elif result["valid"]:
        print("valid")
    else:
        for item in result["errors"]:
            print(f"[{item['check']}] {item['message']}")
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    sys.exit(main())
