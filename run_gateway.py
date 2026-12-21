# Provenance: adapted from YDating run_gateway.py (commit 7279981).
# Changes: the human section of the forum (limits, loopback gateway); environment variable YFORUM_GATEWAY_TOKEN; the state file is human_gateway.json; names YDating -> YForum
"""Run the human gateway of an experiment folder (started by the web application after the server).

Usage: python run_gateway.py <experiment_folder>

Reads ``server_config.json`` (``human.*``), connects to the server actor like a client does, writes
``human_gateway.json`` (host, port, pid; never the token) and serves until interrupted. The per-run
token comes from the ``YFORUM_GATEWAY_TOKEN`` environment variable (at least 16 characters).
"""

import json
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

from YForum.config_validation import ConfigError, load_config
from YForum.ray_utils import configure_ray_environment
from YForum.YGateway import ForumHumanGateway, RateLimiter, serve

STATE_FILE = "human_gateway.json"
EXIT_OK, EXIT_INVALID_CONFIG, EXIT_SERVER_UNREACHABLE = 0, 2, 3


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return EXIT_INVALID_CONFIG
    folder = Path(argv[0]).resolve()
    token = os.environ.get("YFORUM_GATEWAY_TOKEN", "")
    if len(token) < 16:
        print("YFORUM_GATEWAY_TOKEN (>= 16 chars) is required", file=sys.stderr)
        return EXIT_INVALID_CONFIG
    try:
        cfg = load_config(folder / "server_config.json", "config/server_config")
    except (ConfigError, OSError) as exc:
        print(f"invalid server_config.json: {exc}", file=sys.stderr)
        return EXIT_INVALID_CONFIG
    human = cfg["human"]
    if not human["enabled"]:
        print("human participation is disabled in server_config.json", file=sys.stderr)
        return EXIT_INVALID_CONFIG
    configure_ray_environment()  # before "import ray": Ray reads RAY_AUTH_MODE when it is imported
    import ray

    from YForum.ray_security import join_cluster

    ready = folder / "ray_ready.temp"
    deadline = time.time() + 180
    while not ready.exists():
        if time.time() > deadline:
            print("server not ready (no ray_ready.temp)", file=sys.stderr)
            return EXIT_SERVER_UNREACHABLE
        time.sleep(0.2)
    address = (folder / "ray_config.temp").read_text().strip()
    namespace = (folder / "ray_namespace.temp").read_text().strip()
    join_cluster(
        ray, address, namespace=namespace, include_dashboard=False, logging_level=logging.WARNING
    )
    actor = ray.get_actor("Orchestrator", namespace=namespace)

    def call(method, *args):
        return ray.get(getattr(actor, method).remote(*args), timeout=30)

    limits = human["limits"]
    gateway = ForumHumanGateway(
        call,
        RateLimiter(burst=limits["burst"], per_second=limits["requests_per_minute"] / 60.0),
        max_text=limits["max_text_chars"],
        max_actions=limits["max_actions_per_request"],
    )
    gw = human["gateway"]
    server = serve(gateway, token, gw["host"], int(gw["port"]), limits["max_body_bytes"])
    host, port = server.server_address[:2]
    state = folder / STATE_FILE
    tmp = folder / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps({"host": host, "port": port, "pid": os.getpid()}))
    os.replace(tmp, state)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    stop.wait()
    server.shutdown()
    try:
        state.unlink()
    except FileNotFoundError:
        pass
    ray.shutdown()
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
