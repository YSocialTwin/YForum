"""The shared Ray cluster must not belong to an experiment (the keeper of ray_security.py).

Real local Ray clusters: each "server" is a process that calls ``init_server_cluster`` like the runtime does.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from YForum import ray_security as rs

# not importorskip: importing Ray while pytest collects would fix its auth mode for the whole run
if importlib.util.find_spec("ray") is None:
    pytest.skip("Ray is not installed", allow_module_level=True)

pytestmark = [
    pytest.mark.ray,
    pytest.mark.skipif(not rs.keeper_supported(), reason="no cluster keeper on this platform"),
]

# an actor class in a module of the experiment, which the keeper cannot import (as the runtimes' LLM services)
SERVICE = """\
import ray

@ray.remote(num_cpus=0)
class Service:
    def __init__(self, tag):
        self.tag = tag

    def value(self):
        return self.tag
"""

SERVER = """\
import json, sys
from YForum import ray_security as rs

rs.configure_ray_security()  # before Ray is imported, as the server scripts do
import ray

namespace, tag = sys.argv[1], sys.argv[2]
context, joined = rs.init_server_cluster(
    ray, new_cluster_kwargs={"num_cpus": 2}, namespace=namespace, include_dashboard=False
)

from experiment_service import Service

try:
    service = ray.get_actor("service", namespace=namespace)
except ValueError:
    service = Service.options(name="service", lifetime="detached").remote(tag)

def answer(**data):
    print("ANSWER " + json.dumps(data), flush=True)

answer(joined=joined, address=context.address_info["address"], tag=ray.get(service.value.remote()))
for line in sys.stdin:
    command = line.strip()
    if command == "work":
        answer(tag=ray.get(Service.remote("work").value.remote(), timeout=30))
    elif command == "namespaces":
        answer(namespaces=sorted(e["namespace"] for e in ray.util.list_named_actors(all_namespaces=True)))
"""


class Server:
    def __init__(self, folder: Path, namespace: str, tag: str = "first"):
        script = folder / "server.py"
        script.write_text(SERVER, encoding="utf-8")
        (folder / "experiment_service.py").write_text(SERVICE, encoding="utf-8")
        root = str(Path(rs.__file__).resolve().parents[1])
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")])),
        )
        self.process = subprocess.Popen(
            [sys.executable, str(script), namespace, tag],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=env,
        )

    def read(self) -> dict:
        for line in self.process.stdout:
            if line.startswith("ANSWER "):
                return json.loads(line[7:])
        raise AssertionError("the server ended without answering")

    def ask(self, command: str) -> dict:
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        return self.read()

    def stop(self) -> None:
        self.process.kill()
        self.process.wait(timeout=30)


def _keeper_pids(home: Path) -> list:
    log = home / "ray" / rs.KEEPER_LOG
    text = log.read_text(errors="replace") if log.exists() else ""
    return [int(pid) for pid in re.findall(r"keeper (\d+): cluster at", text)]


def _wait(condition, seconds: float = 40.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.5)
    return False


@pytest.fixture
def servers(monkeypatch, tmp_path):
    for key in (
        rs.MODE_ENV,
        rs.LOOPBACK_ENV,
        rs.AUTH_MODE_ENV,
        rs.AUTH_TOKEN_ENV,
        rs.AUTH_TOKEN_PATH_ENV,
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("RAY_ADDRESS", raising=False)
    monkeypatch.delenv(rs.KEEPER_ENV, raising=False)
    monkeypatch.setenv("YSOCIAL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")
    monkeypatch.setenv(rs.KEEPER_IDLE_ENV, "4")
    started = []

    def start(namespace: str, tag: str = "first") -> Server:
        started.append(Server(tmp_path, namespace, tag))
        return started[-1]

    start.home = tmp_path / "home"
    yield start
    for server in started:
        server.stop()
    # the keeper stops by itself once it has no servers
    _wait(lambda: not any(rs._process_alive(pid) for pid in _keeper_pids(start.home)))


def test_stopping_the_first_server_leaves_the_others_running(servers):
    first = servers("a")
    assert first.read()["joined"] is False
    second = servers("b")
    assert second.read()["joined"] is True
    first.stop()
    time.sleep(3)
    assert second.ask("work")["tag"] == "work"


def test_actors_of_a_stopped_experiment_are_discarded(servers):
    first = servers("a")
    first.read()
    second = servers("b")
    second.read()
    first.stop()
    assert _wait(lambda: second.ask("namespaces")["namespaces"] == ["b"])


def test_a_restarted_experiment_gets_new_actors(servers):
    first = servers("a", "old settings")
    first.read()
    servers("b").read()
    first.stop()
    assert servers("a", "new settings").read()["tag"] == "new settings"


def test_actors_are_kept_while_their_namespace_is_in_use(servers):
    first = servers("a", "shared")
    first.read()
    second = servers("a", "other")
    assert second.read()["tag"] == "shared"
    first.stop()
    time.sleep(7)
    assert second.ask("namespaces")["namespaces"] == ["a"]


def test_servers_started_together_share_one_keeper(servers):
    both = [servers("a"), servers("b")]
    answers = [server.read() for server in both]
    assert answers[0]["address"] == answers[1]["address"]
    assert sorted(answer["joined"] for answer in answers) == [False, True]
    assert len(_keeper_pids(servers.home)) == 1


def test_the_keeper_stops_when_no_server_uses_it(servers):
    server = servers("a")
    server.read()
    (keeper,) = _keeper_pids(servers.home)
    server.stop()
    assert _wait(lambda: not rs._process_alive(keeper))
    assert rs.find_reusable_cluster(keeper_only=True) is None
