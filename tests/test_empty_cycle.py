"""G1: the empty cycle runs end to end through the real entry points on a local Ray cluster.

2 simulated days x 24 slots and no agents, with 1 and with 3 clients: server start, registration, barrier,
heartbeats, logs, completion, clean shutdown and no Ray process left behind. Ported in spirit from
YDating/tests/test_empty_cycle.py (test_two_days_without_actions, test_two_clients_cross_the_barrier_together).
Marked ``ray``: it starts a cluster, so the GitHub CI does not run it (``scripts/run_gate_tests.sh G1`` does).
"""

import json
import os
import subprocess

import pytest

from tests.conftest import REPO_ROOT
from tests.ray_helpers import (
    MARKERS,
    RunningServer,
    execution_log,
    ray_processes,
    request_log,
    rounds,
    start_client,
    summary,
    wait_for_no_new_ray_processes,
)

pytestmark = [pytest.mark.ray, pytest.mark.timeout(300)]

DAYS, SLOTS = 2, 24


@pytest.fixture(autouse=True)
def _local_ray(monkeypatch):
    monkeypatch.setenv("RAY_AUTH_MODE", os.environ.get("RAY_AUTH_MODE", "disabled"))


@pytest.fixture
def ray_baseline():
    """Ray processes already running before the test: they are not ours and not orphans."""
    return ray_processes()


def configure(folder, clients):
    path = folder / "server_config.json"
    config = json.loads(path.read_text())
    config["min_to_start"] = clients
    path.write_text(json.dumps(config))


@pytest.mark.parametrize("clients", [1, 3])
def test_empty_cycle_with_n_clients(experiment, ray_baseline, clients):
    import ray

    folder = experiment("empty_cycle")
    configure(folder, clients)
    names = [f"client_{i}" for i in range(1, clients + 1)]

    with RunningServer(folder) as server:
        processes = {name: start_client(folder, name) for name in names}
        for name, process in processes.items():
            output, _ = process.communicate(timeout=240)
            assert process.returncode == 0, f"{name}: {output}"

    # clean shutdown of the server: exit 0 on SIGTERM and its markers removed
    assert server.returncode == 0
    assert not any((folder / marker).exists() for marker in MARKERS)

    # same rounds for everybody: 48 slots played plus the round the clock moved to, each once
    played = rounds(folder)
    assert len(played) == DAYS * SLOTS + 1
    assert played[0] == (0, 0) and played[-1] == (DAYS, 0)  # stored from 0, Q-12 = B
    assert len(set(played)) == len(played)
    for name in names:
        result = summary(folder, name)
        assert result["slots_run"] == DAYS * SLOTS
        assert (result["start_day"], result["last_day"], result["last_slot"]) == (1, DAYS, SLOTS)
        log = execution_log(folder, name)
        assert f"completed after {DAYS * SLOTS} slots" in log
        assert log.count('"summary_type": "hourly"') == DAYS * SLOTS
        assert "Client natural completion reached" in log

    # no client late: every registration reached the server before the first slot was handed out
    requests = request_log(folder)
    paths = [entry["path"] for entry in requests]
    assert paths.count("register_client") == clients
    assert paths.count("submit_actions") == clients * DAYS * SLOTS
    assert paths.count("complete_client") == clients
    assert paths.count("heartbeat") >= clients
    assert max(i for i, p in enumerate(paths) if p == "register_client") < paths.index(
        "submit_actions"
    )
    assert all(entry["status_code"] == 200 for entry in requests)

    # no orphan: the test process never joined a cluster, and every Ray process that appeared is gone
    assert not ray.is_initialized()
    assert wait_for_no_new_ray_processes(ray_baseline) == {}


def test_a_second_run_resumes_from_the_persisted_round(experiment, ray_baseline):
    folder = experiment("empty_cycle")
    for _ in range(2):  # the second run joins where the first stopped
        with RunningServer(folder):
            client = start_client(folder)
            output, _ = client.communicate(timeout=240)
            assert client.returncode == 0, output
    played = rounds(folder)
    assert played[-1] == (2 * DAYS, 0)
    assert len(played) == 2 * DAYS * SLOTS + 1
    assert wait_for_no_new_ray_processes(ray_baseline) == {}


def test_run_local_script_with_three_clients(experiment, ray_baseline):
    folder = experiment("empty_cycle")
    configure(folder, 3)
    result = subprocess.run(
        ["bash", "scripts/run_local.sh", str(folder), "3"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=280,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(rounds(folder)) == DAYS * SLOTS + 1
    for i in (1, 2, 3):
        assert summary(folder, f"client_{i}")["slots_run"] == DAYS * SLOTS
    assert wait_for_no_new_ray_processes(ray_baseline) == {}
