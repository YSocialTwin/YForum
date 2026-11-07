#!/usr/bin/env python3
"""Check that every route in tests/parity/routes.csv has a normal and an edge golden request.

Usage: python tools/check_golden_coverage.py [--golden tests/golden] [--routes tests/parity/routes.csv]
Routes listed in tests/parity/golden-exclusions.md (as `/path`) are reported separately.
Exit status 1 if a non-excluded route lacks a normal or an edge step.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="tests/golden")
    ap.add_argument("--routes", default="tests/parity/routes.csv")
    ap.add_argument("--exclusions", default="tests/parity/golden-exclusions.md")
    a = ap.parse_args()
    seen = {}
    for f in sorted(Path(a.golden).glob("*/requests.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            seen.setdefault(r["path"], set()).add(r["kind"])
    excl_text = Path(a.exclusions).read_text(encoding="utf-8") if Path(a.exclusions).exists() else ""
    excluded = set(re.findall(r"`(/[A-Za-z0-9_/]+)`", excl_text))
    missing, excl = [], []
    rows = list(csv.DictReader(open(a.routes, encoding="utf-8")))
    for r in rows:
        kinds = seen.get(r["path"], set())
        if {"normal", "edge"} <= kinds:
            continue
        (excl if r["path"] in excluded else missing).append(f'{r["path"]} (have: {sorted(kinds) or "none"})')
    print(f"{len(rows)} routes; {len(rows) - len(missing) - len(excl)} fully covered; {len(excl)} documented exclusions; {len(missing)} missing")
    for m in missing:
        print("  MISSING", m)
    for e in excl:
        print("  excluded", e)
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
