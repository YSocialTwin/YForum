#!/usr/bin/env python3
"""Progress of the implementation by phase.

Reads ``docs/parity/routes.csv`` (every route of the reference with the phase that covers it) and the status
column of ``docs/phases.md`` (``da fare``, ``in corso``, ``fatta``) and prints, for each phase, its gate, status,
the routes assigned to it and the routes covered (those of the phases that are ``fatta``).

It also prints one row per route (route, phase, status, tests). The tests of a route come from
``docs/parity/route_tests.csv``. A route of a phase that is ``fatta`` is ``verde`` when it lists at least one test
file and every listed file exists (with ``--run-tests`` the files are also executed with pytest), otherwise
``ROSSA``. A route of a phase ``in corso`` is ``in corso``; a route of a phase ``da fare`` is ``non ancora``.

usage: scripts/parity_status.py [--routes FILE] [--phases FILE] [--route-tests FILE] [--run-tests] [--json]
Exit code: 0; 1 when a route of a finished phase is not green; 2 when a route names a phase that is not in
phases.md or a status is not one of the three.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("da fare", "in corso", "fatta")
ROW = re.compile(r"^\|\s*(F\d+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$")


def read_phases(path):
    """[{phase, title, gate, status}] in file order."""
    phases = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            phase, title, gate, status = match.groups()
            phases.append({"phase": phase, "title": title, "gate": gate, "status": status})
    return phases


def read_routes(path):
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_route_tests(path):
    """{route path: [test files]}; empty when the file does not exist."""
    if not path or not Path(path).exists():
        return {}
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return {
            row["path"]: [t for t in row["tests"].split(";") if t] for row in csv.DictReader(handle)
        }


def route_rows(routes, phases, route_tests, run_tests=False):
    """One row per route: route, phase, status, tests (+ ``problem`` text when a finished route is red)."""
    state = {p["phase"]: p["status"] for p in phases}
    passed = {}
    rows = []
    for route in routes:
        tests = route_tests.get(route["path"], [])
        status = state[route["phase"]]
        problem = ""
        if status == "fatta":
            missing = [t for t in tests if not (ROOT / t).exists()]
            if not tests:
                problem = "no test listed"
            elif missing:
                problem = "missing test file: " + ", ".join(missing)
            elif run_tests:
                for t in tests:
                    if t not in passed:
                        run = subprocess.run(
                            [sys.executable, "-m", "pytest", "-q", "-x", t],
                            cwd=ROOT,
                            capture_output=True,
                            text=True,
                        )
                        passed[t] = run.returncode == 0
                failed = [t for t in tests if not passed[t]]
                if failed:
                    problem = "failing: " + ", ".join(failed)
            label = "ROSSA" if problem else "verde"
        elif status == "in corso":
            label = "in corso"
        else:
            label = "non ancora"
        rows.append(
            {
                "route": route["path"],
                "methods": route["method"],
                "phase": route["phase"],
                "status": label,
                "tests": tests,
                "problem": problem,
            }
        )
    return rows


def build(routes_path, phases_path, route_tests_path=None, run_tests=False):
    phases = read_phases(phases_path)
    known = {p["phase"] for p in phases}
    problems = []
    for p in phases:
        if p["status"] not in STATUSES:
            problems.append(
                f"{p['phase']}: unknown status {p['status']!r} (use one of {', '.join(STATUSES)})"
            )
    routes = read_routes(routes_path)
    counts = Counter(r["phase"] for r in routes)
    for phase in sorted(set(counts) - known):
        problems.append(
            f"{counts[phase]} route(s) assigned to {phase}, which is not in {Path(phases_path).name}"
        )
    if problems:
        return None, problems
    for p in phases:
        p["routes"] = counts.get(p["phase"], 0)
        p["covered"] = p["routes"] if p["status"] == "fatta" else 0
    total = sum(p["routes"] for p in phases)
    covered = sum(p["covered"] for p in phases)
    rows = route_rows(routes, phases, read_route_tests(route_tests_path), run_tests)
    data = {"total_routes": total, "covered_routes": covered, "phases": phases, "routes": rows}
    return data, []


def render(data):
    lines = [f"{'Phase':<6}{'Status':<10}{'Routes':>7}{'Covered':>9}  Gate / title"]
    for p in data["phases"]:
        lines.append(
            f"{p['phase']:<6}{p['status']:<10}{p['routes']:>7}{p['covered']:>9}  {p['gate']}: {p['title']}"
        )
    total, covered = data["total_routes"], data["covered_routes"]
    percent = round(100 * covered / total) if total else 0
    lines.append(f"Routes covered by finished phases: {covered}/{total} ({percent}%)")
    lines.append("")
    lines.append(f"{'Route':<34}{'Phase':<6}{'Status':<12}Tests")
    for r in data["routes"]:
        tests = ", ".join(t.rsplit("/", 1)[-1] for t in r["tests"]) or "-"
        extra = f"  <- {r['problem']}" if r["problem"] else ""
        lines.append(f"{r['route']:<34}{r['phase']:<6}{r['status']:<12}{tests}{extra}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Progress by phase from routes.csv and phases.md")
    parser.add_argument("--routes", default=str(ROOT / "docs" / "parity" / "routes.csv"))
    parser.add_argument("--phases", default=str(ROOT / "docs" / "phases.md"))
    parser.add_argument(
        "--route-tests", default=str(ROOT / "docs" / "parity" / "route_tests.csv")
    )
    parser.add_argument("--run-tests", action="store_true", help="also execute the listed tests")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    data, problems = build(args.routes, args.phases, args.route_tests, args.run_tests)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 2
    print(json.dumps(data) if args.json else render(data))
    red = [r for r in data["routes"] if r["status"] == "ROSSA"]
    if red:
        print(f"{len(red)} route(s) of a finished phase are not green", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
