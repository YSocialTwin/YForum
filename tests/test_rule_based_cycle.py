"""G5: the rule-based cycle on a local Ray cluster, through the real entry points (scripts/f5_run.py drives them).

Marked ``ray``: one cluster at a time (``scripts/run_gate_tests.sh G5`` runs them), not in the GitHub CI.
"""

import json
import os
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

pytestmark = [pytest.mark.ray, pytest.mark.timeout(300)]


def play(out, *, agents, days, clients, seed, segment_days=None):
    env = dict(os.environ, RAY_AUTH_MODE=os.environ.get("RAY_AUTH_MODE", "disabled"))
    while True:
        done = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "f5_run.py"),
                "run",
                "--out",
                str(out),
                "--agents",
                str(agents),
                "--days",
                str(days),
                "--clients",
                str(clients),
                "--seed",
                str(seed),
                "--segment-days",
                str(segment_days or days),
                "--timeout",
                "120",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=200,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        if (out / "result.json").exists():
            return json.loads((out / "result.json").read_text())


@pytest.mark.parametrize("clients", [1, 2])
def test_a_rule_based_run_completes_without_rejected_actions(tmp_path, clients):
    result = play(tmp_path, agents=100, days=2, clients=clients, seed=3)
    assert result["row_counts"]["post"] > 0
    assert result["row_counts"]["reactions"] > 0
    assert result["row_counts"]["rounds"] == 2 * 24 + 1
    assert all(s["actions_rejected"] == 0 for s in result["segments"])
    assert all(s["server_returncode"] == 0 for s in result["segments"])


def test_two_runs_with_a_fixed_seed_and_one_client_give_the_same_database(tmp_path):
    first = play(tmp_path / "a", agents=100, days=2, clients=1, seed=11)
    second = play(tmp_path / "b", agents=100, days=2, clients=1, seed=11)
    assert first["fingerprint"] == second["fingerprint"]
    other = play(tmp_path / "c", agents=100, days=2, clients=1, seed=12)
    assert other["fingerprint"] != first["fingerprint"]


def test_a_run_split_in_segments_resumes_from_the_saved_roster(tmp_path):
    whole = play(tmp_path / "w", agents=100, days=3, clients=1, seed=5)
    split = play(tmp_path / "s", agents=100, days=3, clients=1, seed=5, segment_days=1)
    assert len(split["segments"]) == 3
    assert all(s["actions_rejected"] == 0 for s in split["segments"])
    for table in ("post", "reactions", "rounds"):
        assert split["row_counts"][table] == whole["row_counts"][table]
