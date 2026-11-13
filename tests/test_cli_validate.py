"""Offline validator: a valid folder passes, each kind of problem is reported with its check.

Ported from YDating/tests/test_cli_validate.py.
"""

import json
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT
from YForum.cli.validate import validate_folder

pytestmark = pytest.mark.unit


def _folder(tmp_path, server=None, client=None):
    (tmp_path / "server_config.json").write_text(json.dumps(server or {}))
    (tmp_path / "client_c1.json").write_text(json.dumps({"client_name": "c1", **(client or {})}))
    return tmp_path


def test_valid_folder_with_named_client_file(tmp_path):
    result = validate_folder(_folder(tmp_path), "client_c1.json")
    assert result == {"valid": True, "errors": []}


def test_the_example_folder_is_valid():
    assert validate_folder(REPO_ROOT / "example" / "empty_cycle") == {"valid": True, "errors": []}


def test_problems_are_reported_by_check(tmp_path):
    folder = _folder(tmp_path, server={"bogus": 1}, client={"num_days": -3})
    checks = {e["check"] for e in validate_folder(folder, "client_c1.json")["errors"]}
    assert {"server_config", "client_config"} <= checks


def test_missing_folder_and_missing_server_config(tmp_path):
    assert validate_folder(tmp_path / "nope")["errors"][0]["check"] == "folder"
    assert validate_folder(tmp_path)["errors"][0]["check"] == "server_config"


def test_slots_per_day_must_match_between_server_and_client(tmp_path):
    folder = _folder(
        tmp_path, server={"simulation": {"num_slots_per_day": 12}}, client={"num_slots_per_day": 24}
    )
    errors = validate_folder(folder, "client_c1.json")["errors"]
    assert [e["check"] for e in errors] == ["consistency"]


def test_cli_exit_codes_and_json(tmp_path):
    folder = _folder(tmp_path)
    cmd = [sys.executable, "-m", "YForum.cli.validate", "--config", str(folder), "--json"]
    ok = subprocess.run(
        cmd + ["--client-config", "client_c1.json"], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert ok.returncode == 0 and json.loads(ok.stdout)["valid"] is True
    # no default client file: only the server is checked
    assert subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True).returncode == 0
    bad = subprocess.run(
        cmd + ["--client-config", "missing.json"], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert bad.returncode == 2 and json.loads(bad.stdout)["errors"][0]["check"] == "client_config"
    plain = subprocess.run(cmd[:-1], cwd=REPO_ROOT, capture_output=True, text=True)
    assert plain.returncode == 0 and plain.stdout.strip() == "valid"
