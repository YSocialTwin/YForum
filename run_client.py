# Provenance: adapted from YDating run_client.py (commit 7279981).
# Changes: F5: the client gets the experiment folder (population, network and roster files); no prompt overrides or language-model agents (F6); names YDating -> YForum; the summary file is named after the client name (no ":" in file names)
"""Client entry point of YForum.

Reads ``client_config.json`` from the experiment folder, validates it, connects to the Ray cluster
the server wrote in ``ray_config.temp`` and runs the client until its planned days are done.
"""

import argparse
import json
import logging
import re
import sys
import time
import traceback
from pathlib import Path

from YForum.ray_utils import configure_ray_environment

# Before the first "import ray": Ray reads RAY_AUTH_MODE when it is imported.
configure_ray_environment()

import ray  # noqa: E402

from YForum.common_utils import validate_config_directory  # noqa: E402
from YForum.config_validation import ConfigError, load_config  # noqa: E402
from YForum.ray_security import join_cluster  # noqa: E402
from YForum.YClient.client import SimulationClient  # noqa: E402
from YForum.YServer.logging_utils import JsonFormatter, rotating_handler  # noqa: E402


def setup_logging(config_dir: Path, client_name: str, logging_config: dict) -> logging.Logger:
    """Execution log (JSON, rotated and compressed) and optional console mirror."""
    log_dir = config_dir / "logs"
    log_dir.mkdir(exist_ok=True)
    logger = logging.getLogger(f"YForum.Client.{client_name}")
    logger.setLevel(logging.INFO)
    logger.handlers = []
    if logging_config.get("enable_execution_log", True):
        logger.addHandler(
            rotating_handler(log_dir / f"{client_name}_execution.log", JsonFormatter())
        )
    if logging_config.get("enable_console_log", True):
        console = logging.StreamHandler()
        console.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(console)
    return logger


def wait_for_server_ready(config_dir: Path, timeout_seconds: int = 180) -> None:
    """Wait for the marker the server writes once its actor answers."""
    ready_file = config_dir / "ray_ready.temp"
    deadline = time.monotonic() + max(1, timeout_seconds)
    while time.monotonic() < deadline:
        if ready_file.exists():
            return
        time.sleep(0.5)
    raise FileNotFoundError(
        f"{ready_file} not found after {timeout_seconds} seconds: is the server running?"
    )


def _run(config, config_dir, client_name, client_id, logger) -> None:
    """Connect to the server and run the client until its planned days are done."""
    wait_for_server_ready(config_dir)
    ray_address = config["ray_address"] or (config_dir / "ray_config.temp").read_text().strip()
    namespace = config["namespace"] or (config_dir / "ray_namespace.temp").read_text().strip()
    join_cluster(
        ray, ray_address, namespace=namespace, ignore_reinit_error=True, include_dashboard=False
    )
    server = ray.get_actor("Orchestrator", namespace=namespace)

    client = SimulationClient(config, server, client_id, logger, base_path=config_dir)
    summary = client.run()
    logger.info("Client shutdown complete", extra={"extra_data": summary})
    (config_dir / f"client_summary_{client_name}.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(f"--- {client_id} done: {summary['slots_run']} slots ---")
    ray.shutdown()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="YForum client: runs a group of agents")
    parser.add_argument(
        "--config", type=str, default=".", help="Experiment folder containing client_config.json"
    )
    parser.add_argument(
        "--client-name",
        type=str,
        default=None,
        help="Overrides client_name (several clients, one file)",
    )
    parser.add_argument(
        "--client-config",
        type=str,
        default=None,
        help="Client configuration file (default: client_config.json in the experiment folder)",
    )
    args = parser.parse_args(argv)

    config_dir = validate_config_directory(
        args.config, required_files=[args.client_config or "client_config.json"]
    )
    client_file = config_dir / (args.client_config or "client_config.json")
    if args.client_config and Path(args.client_config).is_absolute():
        client_file = Path(args.client_config)
    try:
        config = load_config(client_file, "config/client_config")
    except ConfigError as exc:
        print(f"Error: invalid {client_file.name}: {exc}")
        return 1
    if args.client_name:
        config["client_name"] = args.client_name

    client_name = config["client_name"]
    client_id = f"{config_dir.name}:{client_name}"
    logger = setup_logging(config_dir, client_name, config["logging"])

    try:
        _run(config, config_dir, client_name, client_id, logger)
    except KeyboardInterrupt:
        logger.info("Client interrupted")
        return 130
    except (
        Exception
    ) as exc:  # noqa: BLE001 - whatever stops the client is recorded for the host application
        # The record YWeb reads to tell why a client stopped (level ERROR with error_type, error_message, exit_code,
        # as the instant messaging client writes it); the traceback still goes to the console.
        lines = [line for line in str(exc).strip().splitlines() if line.strip()]
        # the first "SomeError: what happened" line of a remote traceback is the original cause
        cause = next(
            (l for l in lines if re.match(r"^[\w.]*(Error|Exception)\b[\w.]*: ", l.strip())), None
        )
        logger.error(
            f"Client stopped by an error: {type(exc).__name__}",
            extra={
                "extra_data": {
                    "error_type": type(exc).__name__,
                    "error_message": (cause or (lines[-1] if lines else "")).strip()[:500],
                    "exit_code": 1,
                }
            },
        )
        traceback.print_exc()
        try:
            ray.shutdown()
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
