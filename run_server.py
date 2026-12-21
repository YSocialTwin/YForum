# Provenance: adapted from YDating run_server.py (commit 7279981).
# Changes: server configuration reduced to seed, simulation, logging, redis, reset_db, modules and perspective_api; the federation (F11) and human sections are passed on; domain sections removed; F2: reset_db is applied by the server core, redis is passed on; names YDating -> YForum
"""Server entry point of YForum.

Reads ``server_config.json`` from the experiment folder, validates it against its JSON Schema,
creates the database if needed, starts (or joins) a Ray cluster and runs the orchestrator actor
until interrupted. It does not need YSocial.
"""

import argparse
import hashlib
import json
import logging
import signal
import sys
import time
from pathlib import Path

from YForum.ray_utils import configure_ray_environment

# Before the first "import ray": Ray reads RAY_AUTH_MODE when it is imported.
configure_ray_environment()

import ray  # noqa: E402

from YForum.common_utils import validate_config_directory  # noqa: E402
from YForum.config_validation import ConfigError, load_config  # noqa: E402
from YForum.ray_security import init_server_cluster  # noqa: E402
from YForum.utils.init_db import database_exists, initialize_database  # noqa: E402
from YForum.YServer.logging_utils import JsonFormatter, rotating_handler  # noqa: E402
from YForum.YServer.server import ForumServer  # noqa: E402


def build_isolated_namespace(base_namespace: str, config_dir: Path) -> str:
    """A stable per-experiment namespace, so servers sharing one Ray cluster do not clash."""
    digest = hashlib.sha256(str(config_dir.resolve()).encode()).hexdigest()[:10]
    return f"{base_namespace}_{digest}"


def build_server_simulation_config(config: dict) -> dict:
    """The part of the configuration the server actor needs."""
    result = {
        "seed": config.get("seed", 0),
        "simulation": dict(config.get("simulation", {})),
        "logging": dict(config.get("logging", {})),
    }
    # forum keys (F2) are passed on when the configuration has them (a validated one always does)
    for key in (
        "redis",
        "reset_db",
        "modules",
        "share_enabled",
        "perspective_api",
        "experiment_name",
        "sentiment_annotation",
        "emotion_annotation",
        "toxicity_annotation",
        "annotation_workers",
        "annotation_queue",
        "stress_reward",
        "stress_reward_enabled",
        "federation",
        "human",
    ):
        if key in config:
            result[key] = json.loads(json.dumps(config[key]))
    return result


def wait_for_orchestrator_ready(server_handle, logger=None, timeout_seconds: int = 180) -> bool:
    """Wait until the orchestrator actor answers a ping."""
    deadline = time.monotonic() + max(1, timeout_seconds)
    last_error = None
    while time.monotonic() < deadline:
        try:
            ray.get(server_handle.is_ready.remote())
            return True
        except Exception as exc:  # the actor is still starting
            last_error = exc
            time.sleep(1)
    if logger:
        logger.error(f"Orchestrator did not become ready: {last_error}")
    return False


def setup_logging(config_dir: Path, server_name: str, logging_config: dict) -> logging.Logger:
    """Server log (JSON, rotated and compressed) and optional console mirror."""
    log_dir = config_dir / "logs"
    log_dir.mkdir(exist_ok=True)
    logger = logging.getLogger("YForum.Server")
    logger.setLevel(logging.INFO)
    logger.handlers = []
    if logging_config.get("enable_server_log", True):
        logger.addHandler(rotating_handler(log_dir / f"{server_name}_server.log", JsonFormatter()))
    if logging_config.get("enable_console_log", True):
        console = logging.StreamHandler()
        console.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(console)
    return logger


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="YForum server: Ray orchestrator of the simulation"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=".",
        help="Experiment folder containing server_config.json (default: current directory)",
    )
    args = parser.parse_args(argv)

    config_dir = validate_config_directory(args.config, required_files=["server_config.json"])
    try:
        config = load_config(config_dir / "server_config.json", "config/server_config")
    except ConfigError as exc:
        print(f"Error: invalid server_config.json: {exc}")
        return 1

    server_name = config["server_name"]
    namespace = build_isolated_namespace(config["namespace"], config_dir)
    db_config = json.loads(json.dumps(config["database"]))
    if db_config["type"] == "postgresql":
        pg = db_config["postgresql"]
        pg["database"] = f"{pg['database']}_{server_name}"
    logger = setup_logging(config_dir, server_name, config["logging"])
    logger.info("Server configuration loaded", extra={"extra_data": {"server_name": server_name}})

    if not database_exists(db_config, config_dir):
        print("--- Initializing new database ---")
        if not initialize_database(db_config, config_dir, logger):
            logger.error("Failed to initialize database. Exiting.")
            return 1
    else:
        print("--- Using existing database ---")

    address = config["address"]
    init_kwargs = {"include_dashboard": False, "namespace": namespace}
    explicit_url = None
    if address and address != "auto":
        explicit_url = (
            address
            if address.startswith("ray://")
            else (f"ray://{address}:{config['port']}" if config.get("port") else address)
        )
    # Joins explicit_url, else a cluster started by this installation, else starts one; refuses exposed ports.
    context, _ = init_server_cluster(ray, explicit_url, **init_kwargs)
    ray_address = context.address_info["address"]

    (config_dir / "ray_config.temp").write_text(ray_address)
    (config_dir / "ray_namespace.temp").write_text(namespace)
    ready_file = config_dir / "ray_ready.temp"
    if ready_file.exists():
        ready_file.unlink()

    print(f"--- Server running on {ray_address} (namespace {namespace}) ---")

    try:
        old_actor = ray.get_actor("Orchestrator", namespace=namespace)
        ray.kill(old_actor, no_restart=True)
    except ValueError:
        pass
    server = ForumServer.options(name="Orchestrator", namespace=namespace).remote(
        db_config=db_config,
        config_path=str(config_dir),
        min_to_start=config["min_to_start"],
        server_name=server_name,
        timeout_seconds=config["timeout_seconds"],
        simulation_config=build_server_simulation_config(config),
    )
    if not wait_for_orchestrator_ready(server, logger=logger):
        raise RuntimeError("Orchestrator failed readiness check")
    ready_file.write_text(f"{namespace}\n")
    logger.info("Orchestrator actor started")
    print("--- Waiting for clients ---")

    def _stop(signum, frame):
        raise KeyboardInterrupt

    # Ctrl+C is ignored by background jobs of a non-interactive shell; SIGTERM stops the server the same way.
    signal.signal(signal.SIGTERM, _stop)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Server shutting down")
        for name in ("ray_config.temp", "ray_namespace.temp", "ray_ready.temp"):
            marker = config_dir / name
            if marker.exists():
                marker.unlink()
        ray.shutdown()
        logger.info("Server shutdown complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
