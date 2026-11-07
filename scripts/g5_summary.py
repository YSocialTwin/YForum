"""Summary of the G5 evidence: throughput, scaling and reproducibility from the runs of scripts/f5_run.py.

    python scripts/g5_summary.py --runs DIR [--campaign DIR] [--json]

DIR holds the 1,000-agent x 7-day runs ``c1``, ``c2``, ``c4`` (1, 2 and 4 clients) and the two 100 x 3 runs ``rep_a`` and
``rep_b`` of the reproducibility check; --campaign is the folder of the mini-campaign (``seed<k>/result.json``).
Criteria (tests/parity/thresholds.md section 3, D-7): 1-client throughput at 100 x 3 not below the reference (2.1 rounds/s,
10 % measurement margin) and the throughput at 1,000 agents grows monotonically with 1, 2 and 4 clients.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

REFERENCE_ROUNDS_PER_SECOND = 2.1
MARGIN = 0.10


def load(path):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", required=True)
    p.add_argument("--campaign")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    runs = Path(args.runs)
    out = {}
    for name in ("c1", "c2", "c4"):
        r = load(runs / name / "result.json")
        out[name] = (
            None
            if r is None
            else {
                "rounds_per_second": r["rounds_per_second"],
                "segments": len(r["segments"]),
                "rejected": sum(s["actions_rejected"] for s in r["segments"]),
                "returncodes": sorted({s["server_returncode"] for s in r["segments"]}),
                "rounds": r["row_counts"]["rounds"],
                "posts": r["row_counts"]["post"],
                "users": r["row_counts"]["user_mgmt"],
            }
        )
    rates = [out[n]["rounds_per_second"] for n in ("c1", "c2", "c4") if out[n]]
    out["scaling_monotone"] = len(rates) == 3 and rates[0] < rates[1] < rates[2]
    a, b = load(runs / "rep_a" / "result.json"), load(runs / "rep_b" / "result.json")
    out["reproducible"] = bool(a and b and a["fingerprint"] == b["fingerprint"])
    out["runs_clean"] = all(
        out[n] and out[n]["rejected"] == 0 and out[n]["returncodes"] == [0]
        for n in ("c1", "c2", "c4")
    )
    if args.campaign:
        speeds = [
            r["rounds_per_second"]
            for r in (load(Path(args.campaign) / f"seed{s}" / "result.json") for s in range(1, 100))
            if r
        ]
        out["throughput_100x3_1client"] = statistics.fmean(speeds) if speeds else None
        out["throughput_ok"] = bool(speeds) and statistics.fmean(
            speeds
        ) >= REFERENCE_ROUNDS_PER_SECOND * (1 - MARGIN)
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        for k, v in out.items():
            print(f"{k}: {v}")
    ok = (
        out["scaling_monotone"]
        and out["reproducible"]
        and out["runs_clean"]
        and out.get("throughput_ok", True)
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
