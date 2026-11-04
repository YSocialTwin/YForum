#!/usr/bin/env python3
"""Summary of the 10,000-user differential runs of gate G4 (``YF_DIFF_REPORT`` JSON lines).

usage: scripts/g4_summary.py FILE [--json]

Each line is one differential test: ``kind`` (``read:<mode>``, ``search``, ``read_mentions``, ``follow_suggestions``),
``indexes`` (YForum ran with the optional performance indexes), comparisons, differences and the median time of a request in
the reference and in YForum. When a kind appears twice the last line counts. The threshold of D-7 is "not slower than the
reference, with a 10 % margin of measurement": ``yforum <= 1.10 * reference``.

Exit code 0 when there is at least one line for every route and mode and none has a difference; the timing verdicts are
printed, not part of the exit code (the gate script reads them from ``--json``).
"""

import json
import sys
from pathlib import Path

MODES = (
    "default",
    "rchrono",
    "rchrono_popularity",
    "rchrono_followers",
    "rchrono_followers_popularity",
    "top",
    "hot",
    "most_commented",
    "rchrono_comments",
    "common_interests",
    "common_user_interests",
    "similar_users_react",
    "similar_users_posts",
)
OTHER = ("search", "read_mentions", "follow_suggestions")
MARGIN = 1.10


def load(path):
    latest = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("users") == 10000:
                latest[(row["kind"], bool(row.get("indexes")))] = row
    return latest


def summarize(path):
    latest = load(path)
    out = {"differences": 0, "missing": [], "rows": [], "timing": {}}
    for kind in [f"read:{m}" for m in MODES] + list(OTHER):
        row = latest.get((kind, False))
        if row is None:
            out["missing"].append(kind)
            continue
        out["differences"] += row["differences"]
        entry = {
            "kind": kind,
            "comparisons": row["comparisons"],
            "differences": row["differences"],
            "reference_ms": row["median_ms"]["reference"],
            "yforum_ms": row["median_ms"]["yforum"],
            "indexed_ms": None,
        }
        indexed = latest.get((kind, True))
        if indexed is not None:
            entry["indexed_ms"] = indexed["median_ms"]["yforum"]
            entry["indexed_differences"] = indexed["differences"]
            out["differences"] += indexed["differences"]
        out["rows"].append(entry)
    reads = [r for r in out["rows"] if r["kind"].startswith("read:")]

    def verdict(key):
        values = [(r["reference_ms"], r[key]) for r in reads if r[key] is not None]
        if len(values) < len(MODES):
            return None
        return {
            "worse": [
                r["kind"]
                for r in reads
                if r[key] is not None and r[key] > MARGIN * r["reference_ms"]
            ],
            "median_reference_ms": sorted(v[0] for v in values)[len(values) // 2],
            "median_yforum_ms": sorted(v[1] for v in values)[len(values) // 2],
        }

    out["timing"] = {"default": verdict("yforum_ms"), "indexes": verdict("indexed_ms")}
    return out


def table(summary):
    lines = [
        "| Rotta o modo | Confronti | Differenze | Riferimento (ms, mediana) | YForum (ms) | YForum con indici opzionali (ms) |",
        "|---|---|---|---|---|---|",
    ]
    for r in summary["rows"]:
        if not r["kind"].startswith("read:") and r["kind"] != "follow_suggestions":
            lines.append(
                f"| {r['kind']} | {r['comparisons']} | {r['differences']} | n/d | n/d | n/d |"
            )
            continue
        ref = "n/d" if r["reference_ms"] != r["reference_ms"] else f"{r['reference_ms']:.1f}"
        yf = "n/d" if r["yforum_ms"] != r["yforum_ms"] else f"{r['yforum_ms']:.1f}"
        ix = (
            "n/d"
            if r["indexed_ms"] is None or r["indexed_ms"] != r["indexed_ms"]
            else f"{r['indexed_ms']:.1f}"
        )
        lines.append(
            f"| {r['kind']} | {r['comparisons']} | {r['differences']} | {ref} | {yf} | {ix} |"
        )
    return "\n".join(lines)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    summary = summarize(argv[0])
    if "--json" in argv:
        print(json.dumps(summary))
    else:
        print(table(summary))
        print(f"differences: {summary['differences']}; missing: {summary['missing']}")
        print(f"timing: {json.dumps(summary['timing'])}")
    return 0 if not summary["missing"] and summary["differences"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
