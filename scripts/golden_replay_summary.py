#!/usr/bin/env python3
"""Replay the golden traces against YForum and print the counts per group and per route.

usage: scripts/golden_replay_summary.py [--json]
Exit code 0 when every difference is a declared deviation (tests/parity/deviations.md), 1 otherwise.
"""

import argparse
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.support.golden_replay import (  # noqa: E402
    GROUPS,
    declared_deviations,
    replay_group,
    snapshot_differences,
    split_outcomes,
)
from tests.support.route_client import RouteClient  # noqa: E402


def summarize() -> dict:
    result = {
        "groups": {},
        "routes": defaultdict(lambda: {"steps": 0, "pass": 0, "deviating": 0, "unexplained": 0}),
        "snapshot_problems": [],
    }
    declared = declared_deviations()
    for group in GROUPS:
        with tempfile.TemporaryDirectory() as folder:
            client = RouteClient(Path(folder))
            try:
                outcomes = replay_group(group, client)
                result["snapshot_problems"] += snapshot_differences(group, client)
            finally:
                client.close()
        unexpected, stale = split_outcomes(group, outcomes)
        played = [o for o in outcomes if o.outcome != "skipped"]
        deviating = [o for o in played if o.outcome == "fail" and (group, o.name) in declared]
        result["groups"][group] = {
            "steps": len(outcomes),
            "replayed": len(played),
            "skipped_other_phase": len(outcomes) - len(played),
            "pass": sum(1 for o in played if o.outcome == "pass"),
            "deviating": len(deviating),
            "unexplained": len(unexpected),
            "stale_deviations": len(stale),
        }
        for o in played:
            row = result["routes"][o.path]
            row["steps"] += 1
            row["pass"] += o.outcome == "pass"
            row["deviating"] += o in deviating
            row["unexplained"] += o in unexpected
    result["routes"] = dict(sorted(result["routes"].items()))
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    data = summarize()
    bad = sum(g["unexplained"] + g["stale_deviations"] for g in data["groups"].values())
    bad += len(data["snapshot_problems"])
    if args.json:
        print(json.dumps(data))
    else:
        print(
            f"{'group':<18}{'steps':>6}{'replayed':>9}{'pass':>6}{'deviating':>10}{'unexplained':>12}{'skipped':>9}"
        )
        for name, g in data["groups"].items():
            print(
                f"{name:<18}{g['steps']:>6}{g['replayed']:>9}{g['pass']:>6}{g['deviating']:>10}"
                f"{g['unexplained']:>12}{g['skipped_other_phase']:>9}"
            )
        total = {
            k: sum(g[k] for g in data["groups"].values())
            for k in ("replayed", "pass", "deviating", "unexplained")
        }
        print(
            f"TOTAL replayed={total['replayed']} pass={total['pass']} deviating={total['deviating']} "
            f"unexplained={total['unexplained']}"
        )
        for problem in data["snapshot_problems"]:
            print("snapshot:", problem)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
