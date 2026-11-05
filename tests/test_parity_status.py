"""scripts/parity_status.py: phase progress from docs/parity/routes.csv and the status column of docs/phases.md."""

import csv
import json
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

SCRIPT = REPO_ROOT / "scripts" / "parity_status.py"

PHASES = """| Fase | Titolo | Gate | Stato |
|---|---|---|---|
| F0 | Baseline | G0 (persona) | fatta |
| F1 | Skeleton | G1 (automatico) | fatta |
| F2 | Data model | G2 (persona) | in corso |
| F3 | Core | G3 (persona) | da fare |
"""

ROUTES = [
    ("POST", "/a", "F1"),
    ("GET", "/b", "F1"),
    ("POST", "/c", "F2"),
    ("POST", "/d", "F3"),
    ("GET", "/e", "F3"),
    ("GET", "/f", "F3"),
]


TESTS = {"/a": "tests/test_server.py", "/b": "tests/test_server.py", "/c": "tests/test_server.py"}


def _run(tmp_path, *extra, routes=ROUTES, phases=PHASES, tests=TESTS):
    routes_file = tmp_path / "routes.csv"
    with routes_file.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "method",
                "path",
                "module",
                "function",
                "endpoint",
                "request_fields",
                "tables",
                "optional_module",
                "phase",
                "source",
            ]
        )
        for method, path, phase in routes:
            writer.writerow([method, path, "m", "f", "f", "", "", "", phase, "x.py:1"])
    tests_file = tmp_path / "route_tests.csv"
    tests_file.write_text(
        "path,tests\n" + "".join(f"{k},{v}\n" for k, v in tests.items()), encoding="utf-8"
    )
    phases_file = tmp_path / "phases.md"
    phases_file.write_text(phases, encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--routes",
            str(routes_file),
            "--phases",
            str(phases_file),
            "--route-tests",
            str(tests_file),
            *extra,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def test_counts_routes_per_phase_and_covers_the_finished_phases(tmp_path):
    result = _run(tmp_path, "--json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["total_routes"] == 6 and data["covered_routes"] == 2
    by_phase = {p["phase"]: p for p in data["phases"]}
    assert (
        by_phase["F1"]["routes"] == 2
        and by_phase["F1"]["covered"] == 2
        and by_phase["F1"]["status"] == "fatta"
    )
    assert by_phase["F2"]["routes"] == 1 and by_phase["F2"]["covered"] == 0
    assert by_phase["F3"]["routes"] == 3 and by_phase["F3"]["status"] == "da fare"
    assert by_phase["F0"]["routes"] == 0 and by_phase["F1"]["gate"] == "G1 (automatico)"


def test_text_report_lists_every_phase_and_the_total(tmp_path):
    out = _run(tmp_path).stdout
    for phase in ("F0", "F1", "F2", "F3"):
        assert phase in out
    assert "2/6" in out and "33%" in out


def test_route_table_has_one_row_per_route_with_the_phase_status(tmp_path):
    data = json.loads(_run(tmp_path, "--json").stdout)
    rows = {r["route"]: r for r in data["routes"]}
    assert len(rows) == 6
    assert rows["/a"]["status"] == "verde" and rows["/a"]["tests"] == ["tests/test_server.py"]
    assert rows["/c"]["status"] == "in corso"
    assert rows["/d"]["status"] == "non ancora"
    out = _run(tmp_path).stdout
    assert "Route" in out and "non ancora" in out and "verde" in out


def test_a_finished_route_without_a_test_is_red_and_fails(tmp_path):
    result = _run(tmp_path, tests={"/a": "tests/test_server.py"})
    assert result.returncode == 1 and "ROSSA" in result.stdout


def test_a_finished_route_with_a_missing_test_file_is_red(tmp_path):
    result = _run(tmp_path, tests={**TESTS, "/b": "tests/test_nope.py"})
    assert result.returncode == 1 and "test_nope.py" in result.stdout


def test_a_phase_in_progress_shows_in_corso(tmp_path):
    phases = PHASES.replace("G3 (persona) | da fare", "G3 (persona) | in corso")
    result = _run(tmp_path, "--json", phases=phases)
    rows = {r["route"]: r for r in json.loads(result.stdout)["routes"]}
    assert result.returncode == 0 and rows["/d"]["status"] == "in corso"


def test_a_route_of_an_unknown_phase_is_an_error(tmp_path):
    result = _run(tmp_path, routes=ROUTES + [("GET", "/z", "F9")])
    assert result.returncode == 2 and "F9" in result.stderr


def test_an_unknown_status_is_an_error(tmp_path):
    result = _run(tmp_path, phases=PHASES.replace("in corso", "boh"))
    assert result.returncode == 2 and "boh" in result.stderr


def test_the_real_repository_is_consistent():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--json"], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    with (REPO_ROOT / "docs" / "parity" / "routes.csv").open(
        newline="", encoding="utf-8"
    ) as handle:
        assert data["total_routes"] == len(list(csv.DictReader(handle))) == 73
    assert sum(p["routes"] for p in data["phases"]) == 73
    assert [p["phase"] for p in data["phases"]] == [f"F{i}" for i in range(14)]
    states = {r["route"]: r for r in data["routes"]}
    assert len(states) == 73
    state = {p["phase"]: p["status"] for p in data["phases"]}
    for row in states.values():
        if state[row["phase"]] == "fatta":
            assert row["status"] == "verde", row
        elif state[row["phase"]] == "da fare":
            assert row["status"] == "non ancora", row


def test_every_status_of_the_real_phases_file_is_one_of_the_three():
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import parity_status

    phases = parity_status.read_phases(REPO_ROOT / "docs" / "phases.md")
    assert len(phases) == 14
    assert [p["phase"] for p in phases if p["status"] not in parity_status.STATUSES] == []
