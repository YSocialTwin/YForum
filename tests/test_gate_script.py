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


def test_g4_is_defined_and_is_superato_only_without_reasons():
    help_text = _run("--help").stdout
    assert "G4" in help_text and "docs/gates/G4-report.md" in help_text
    gate = REPO_ROOT / "scripts" / "gate_g4.sh"
    assert subprocess.run(["bash", "-n", str(gate)]).returncode == 0
    text = gate.read_text(encoding="utf-8")
    assert 'outcome="superato"' in text and 'outcome="non superato"' in text
    assert 'if [ -z "$reasons" ]; then outcome="superato"' in text  # the only way to "superato"
    assert "deviazioni di F4 in attesa della persona" in text  # an open deviation prevents it


def test_g4_summary_reads_the_differential_lines(tmp_path):
    import json
    import sys

    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import g4_summary

    def line(kind, ref, got, differences=0, indexes=True, users=10000):
        return json.dumps(
            {
                "kind": kind,
                "users": users,
                "indexes": indexes,
                "comparisons": 10,
                "differences": differences,
                "median_ms": {"reference": ref, "yforum": got},
            }
        )

    rows = [line(f"read:{m}", 10.0, 10.5) for m in g4_summary.MODES]
    rows += [line(k, 1.0, 1.0) for k in g4_summary.OTHER]
    rows.append(
        line("read:top", 10.0, 12.0)
    )  # repeated lines of a kind: the median of the timings (10.5 and 12.0 -> 11.25, 12 % slower than the reference)
    rows.append(line("read:top", 10.0, 1.0, indexes=False))  # diagnostic run without the indexes
    rows.append(line("read:hot", 10.0, 99.0, users=100))  # other sizes are ignored
    path = tmp_path / "diff.jsonl"
    path.write_text("\n".join(rows), encoding="utf-8")
    summary = g4_summary.summarize(str(path))
    assert summary["differences"] == 0 and summary["missing"] == []
    assert summary["timing"]["default"]["worse"] == ["read:top"]
    assert summary["timing"]["noindex"] is None  # only one mode was measured without the indexes
    path.write_text(
        "\n".join(rows[:-4]), encoding="utf-8"
    )  # without the last lines top is 5 % slower: inside the margin
    assert g4_summary.summarize(str(path))["timing"]["default"]["worse"] == []
    path.write_text(line("read:top", 1.0, 1.0, differences=2), encoding="utf-8")
    assert g4_summary.main([str(path)]) == 1
