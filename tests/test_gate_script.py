"""scripts/run_gate_tests.sh: usage and argument handling (the gate itself runs the whole suite, not from a test)."""

import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

SCRIPT = REPO_ROOT / "scripts" / "run_gate_tests.sh"


def _run(*args):
    return subprocess.run(
        ["bash", str(SCRIPT), *args], cwd=REPO_ROOT, capture_output=True, text=True
    )


def test_script_is_valid_bash():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0


def test_help_names_the_gate_and_the_report():
    result = _run("--help")
    assert result.returncode == 0
    assert "G1" in result.stdout and "docs/gates/G1-report.md" in result.stdout


def test_missing_or_unknown_gate_is_a_usage_error():
    assert _run().returncode == 2
    result = _run("G99")
    assert result.returncode == 2 and "G99" in result.stderr
