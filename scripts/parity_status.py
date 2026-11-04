#!/usr/bin/env python3
"""Progress of the implementation by phase.

Reads ``docs/parity/routes.csv`` (every route of the reference with the phase that covers it) and the status
column of ``docs/phases.md`` (``da fare``, ``in corso``, ``fatta``) and prints, for each phase, its gate, status,
the routes assigned to it and the routes covered (those of the phases that are ``fatta``).

usage: scripts/parity_status.py [--routes FILE] [--phases FILE] [--json]
Exit code: 0, or 2 when a route names a phase that is not in phases.md or a status is not one of the three.
"""

import argparse
import csv
import json
import re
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


def build(routes_path, phases_path):
    phases = read_phases(phases_path)
    known = {p["phase"] for p in phases}
    problems = []
    for p in phases:
        if p["status"] not in STATUSES:
            problems.append(
                f"{p['phase']}: unknown status {p['status']!r} (use one of {', '.join(STATUSES)})"
            )
    counts = Counter(r["phase"] for r in read_routes(routes_path))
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
    return {"total_routes": total, "covered_routes": covered, "phases": phases}, []


def render(data):
    lines = [f"{'Phase':<6}{'Status':<10}{'Routes':>7}{'Covered':>9}  Gate / title"]
    for p in data["phases"]:
        lines.append(
            f"{p['phase']:<6}{p['status']:<10}{p['routes']:>7}{p['covered']:>9}  {p['gate']}: {p['title']}"
        )
    total, covered = data["total_routes"], data["covered_routes"]
    percent = round(100 * covered / total) if total else 0
    lines.append(f"Routes covered by finished phases: {covered}/{total} ({percent}%)")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Progress by phase from routes.csv and phases.md")
    parser.add_argument("--routes", default=str(ROOT / "docs" / "parity" / "routes.csv"))
    parser.add_argument("--phases", default=str(ROOT / "docs" / "phases.md"))
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    data, problems = build(args.routes, args.phases)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 2
    print(json.dumps(data) if args.json else render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
