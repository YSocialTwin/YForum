"""Entry points that need no cluster: argument and configuration handling, namespaces, the offline gateway (its operations are tested in test_human_gateway_acceptance.py)."""

import json
import subprocess
import sys

import pytest

import run_client
import run_offline_gateway
import run_server
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit


def test_namespace_is_stable_per_folder_and_differs_between_folders(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    assert run_server.build_isolated_namespace(
        "forum_sim", a
    ) == run_server.build_isolated_namespace("forum_sim", a)
    assert run_server.build_isolated_namespace(
        "forum_sim", a
    ) != run_server.build_isolated_namespace("forum_sim", b)
    assert run_server.build_isolated_namespace("forum_sim", a).startswith("forum_sim_")


def test_server_actor_configuration_carries_seed_slots_and_logging():
    config = {
        "seed": 7,
        "simulation": {"num_slots_per_day": 12},
        "logging": {"enable_request_log": False},
        "database": {"type": "sqlite"},
    }
    assert run_server.build_server_simulation_config(config) == {
        "seed": 7,
        "simulation": {"num_slots_per_day": 12},
        "logging": {"enable_request_log": False},
    }


def test_server_refuses_an_invalid_configuration_before_starting_ray(tmp_path, capsys):
    (tmp_path / "server_config.json").write_text(json.dumps({"min_to_start": 0}))
    assert run_server.main(["--config", str(tmp_path)]) == 1
    assert "invalid server_config.json" in capsys.readouterr().out


def test_client_refuses_an_invalid_configuration_before_starting_ray(tmp_path, capsys):
    (tmp_path / "client_config.json").write_text(json.dumps({"num_days": -1}))
    assert run_client.main(["--config", str(tmp_path)]) == 1
    assert "invalid client_config.json" in capsys.readouterr().out


def test_missing_folder_or_file_exits_with_an_error(tmp_path):
    with pytest.raises(SystemExit):
        run_server.main(["--config", str(tmp_path / "nope")])
    with pytest.raises(SystemExit):
        run_client.main(["--config", str(tmp_path)])  # no client_config.json


def test_client_waits_for_the_server_marker(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_client.wait_for_server_ready(tmp_path, timeout_seconds=1)
    (tmp_path / "ray_ready.temp").write_text("ns\n")
    run_client.wait_for_server_ready(tmp_path, timeout_seconds=1)


def _gateway(folder, stdin):
    return subprocess.run(
        [sys.executable, "run_offline_gateway.py", str(folder)],
        cwd=REPO_ROOT,
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_offline_gateway_answers_403_while_human_participation_is_off(tmp_path):
    (tmp_path / "server_config.json").write_text("{}")
    result = _gateway(tmp_path, json.dumps({"op": "register", "body": {}}))
    answer = json.loads(result.stdout)
    assert result.returncode == 0 and answer["status"] == 403 and answer["ok"] is False


def test_offline_gateway_rejects_bad_input(tmp_path):
    (tmp_path / "server_config.json").write_text("{}")
    assert _gateway(tmp_path, "{not json").returncode == 2
    assert _gateway(tmp_path, "[1]").returncode == 2
    assert _gateway(tmp_path / "missing", "{}").returncode == 2
    assert run_offline_gateway.main([]) == 2
