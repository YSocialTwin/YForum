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


def test_help_names_g2_and_says_it_does_not_decide():
    result = _run("--help")
    assert "G2" in result.stdout and "docs/gates/G2-report.md" in result.stdout
    assert "not that G2 is approved" in result.stdout


def test_g2_script_is_valid_bash_and_derives_the_outcome_from_the_recorded_answers():
    gate = REPO_ROOT / "scripts" / "gate_g2.sh"
    assert subprocess.run(["bash", "-n", str(gate)]).returncode == 0
    text = gate.read_text(encoding="utf-8")
    assert "non è un'approvazione" in text  # the report says what a PASS is not
    # the outcome line is derived from the files that record the person's answers, not typed
    assert 'outcome="Esiti delle decisioni della persona non ancora registrati' in text
    assert "schema_allowlist.md" in text and "docs/decisions.md" in text


def test_missing_or_unknown_gate_is_a_usage_error():
    assert _run().returncode == 2
    result = _run("G99")
    assert result.returncode == 2 and "G99" in result.stderr


def test_g3_is_defined_and_never_decides():
    help_text = _run("--help").stdout
    assert "G3" in help_text and "docs/gates/G3-report.md" in help_text
    gate = REPO_ROOT / "scripts" / "gate_g3.sh"
    assert subprocess.run(["bash", "-n", str(gate)]).returncode == 0
    text = gate.read_text(encoding="utf-8")
    assert 'outcome="in attesa della persona"' in text
    lowered = text.lower()
    assert "approvato**" not in lowered and "**go" not in lowered
