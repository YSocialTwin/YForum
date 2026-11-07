"""The G5 mini-campaign: the rule-based baseline scenario on YForum against the reference (tests/parity/baseline-metrics.json).

    python scripts/g5_campaign.py run --out DIR [--seeds 1 2 3] [--extra-seeds 17]
    python scripts/g5_campaign.py report --out DIR [--json FILE] [--md FILE]

``run`` plays 100 agents x 3 days with one client through Ray for every seed (resumable: a finished seed is skipped;
every seed takes a few seconds). ``extra-seeds`` adds seeds 4.. that are reported separately (supplementary evidence,
not part of the gate). ``report`` applies the criteria of tests/parity/thresholds.md section 2 to the metrics of the seeds
of the reference:

  (a) |mean_YF - mean_ref| <= 1 sigma_ref, sigma_ref the sample std between the reference seeds (scalar metrics and
      per-day totals); not used for metrics whose reference mean is below 1 (near zero), which use (b) only;
  (b) two-sided Mann-Whitney U test per metric (exact for small samples, normal approximation with tie correction above), Holm correction over all the metrics, alpha 0.05. With 3 seeds
      on each side the smallest possible p is 0.1, so (b) cannot reject at this size and says so.
  Per-slot profiles (24 slots x 4 kinds) are compared per kind with a two-sample Kolmogorov-Smirnov test over the pooled
  slot values (b) and the count of slots beyond 1 sigma is reported for information (with 3 reference seeds a fraction
  of the slots is beyond 1 sigma by chance alone).
Thresholds are those of the document and are never changed here.
"""

import argparse
import itertools
import json
import math
import sqlite3
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
BASELINE = ROOT / "tests" / "parity" / "baseline-metrics.json"
SKIP_PREFIXES = (
    "db_row_counts.",
    "requests_",
    "rounds_",
    "wall_",
    "llm_calls",
    "sentiment_",
    "db_fingerprint",
)
ALPHA = 0.05


def flat(d):
    from run_baseline import flatten

    return {
        k: float(v)
        for k, v in flatten(d).items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    }


def run(args):
    seeds = list(args.seeds) + list(range(4, 4 + args.extra_seeds))
    for seed in seeds:
        out = Path(args.out) / f"seed{seed}"
        if (out / "result.json").exists():
            continue
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "f5_run.py"),
                "run",
                "--out",
                str(out),
                "--agents",
                "100",
                "--days",
                "3",
                "--clients",
                "1",
                "--seed",
                str(seed),
                "--segment-days",
                "3",
                "--timeout",
                "60",
            ],
            check=True,
            capture_output=True,
        )
        print(f"seed {seed} done", flush=True)
    return 0


def mwu_p(x, y):
    """Two-sided Mann-Whitney U p-value: exact (mid-ranks, every split of the pooled sample) for small samples, else normal."""
    n, m = len(x), len(y)
    pooled = list(x) + list(y)
    order = sorted(range(len(pooled)), key=lambda i: pooled[i])
    ranks = [0.0] * len(pooled)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and pooled[order[j + 1]] == pooled[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    u_obs = sum(ranks[:n]) - n * (n + 1) / 2
    mean_u = n * m / 2
    if math.comb(n + m, n) > 20000:  # normal approximation with the tie correction
        big_n = n + m
        counts = {}
        for v in pooled:
            counts[v] = counts.get(v, 0) + 1
        tie = sum(c**3 - c for c in counts.values())
        var = n * m / 12 * (big_n + 1 - tie / (big_n * (big_n - 1)))
        if var <= 0:
            return 1.0
        z = (abs(u_obs - mean_u) - 0.5) / math.sqrt(var)
        return math.erfc(max(z, 0.0) / math.sqrt(2))
    count = total = 0
    for idx in itertools.combinations(range(n + m), n):
        u = sum(ranks[i] for i in idx) - n * (n + 1) / 2
        total += 1
        if abs(u - mean_u) >= abs(u_obs - mean_u) - 1e-9:
            count += 1
    return count / total


def ks_p(x, y):
    """Two-sample Kolmogorov-Smirnov, asymptotic two-sided p-value."""
    xs, ys = sorted(x), sorted(y)
    n, m = len(xs), len(ys)
    d = 0.0
    for v in sorted(set(xs + ys)):
        fx = sum(1 for a in xs if a <= v) / n
        fy = sum(1 for a in ys if a <= v) / m
        d = max(d, abs(fx - fy))
    en = math.sqrt(n * m / (n + m))
    lam = (en + 0.12 + 0.11 / en) * d
    if lam < 1e-9:
        return 1.0
    p = 2 * sum((-1) ** (k - 1) * math.exp(-2 * (k * lam) ** 2) for k in range(1, 101))
    return max(0.0, min(1.0, p))


def holm(pvalues):
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted = [0.0] * len(pvalues)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def load_yf(out, seeds):
    runs = {}
    for seed in seeds:
        path = Path(out) / f"seed{seed}" / "result.json"
        if path.exists():
            runs[seed] = flat(json.loads(path.read_text())["metrics"])
    return runs


def reference_metrics(db_path):
    """The baseline metrics of a reference run without the ``Admin`` row of the reference's clean database.

    The reference metric tool filters ``username != 'admin'`` (the intent is to leave the account out) but the row is
    called ``Admin`` and SQLite compares case-sensitively, so tests/parity/baseline-metrics.json counts it among the
    users. YForum creates no such row (open question Q-31), so the comparison leaves it out of the reference too: the
    copy of the database is edited, the reference and the metric tool are not.
    """
    import shutil
    import tempfile

    from run_baseline import compute_metrics

    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "server.db"
        shutil.copy(db_path, copy)
        con = sqlite3.connect(str(copy))
        con.execute("update user_mgmt set username = 'admin' where username = 'Admin'")
        con.commit()
        con.close()
        return compute_metrics(copy, 3, 100)


def family(key):
    if key.startswith("per_slot."):
        return "per_slot"
    if key.startswith("per_day."):
        return "per_day"
    return "scalar"


def report(args):
    n_seeds = args.k
    seeds = tuple(range(1, n_seeds + 1))
    if args.ref_runs:
        ref = {}
        for s in seeds:
            path = Path(args.ref_runs) / "rule_based" / f"seed{s}" / "server.db"
            if not path.exists():
                print(f"missing reference run {path}", file=sys.stderr)
                return 2
            ref[s] = flat(reference_metrics(path))
    else:
        base = json.loads(BASELINE.read_text())["rule_based"]
        ref = {s: flat(base[str(s)]) for s in seeds}
    yf = load_yf(args.out, seeds)
    extra = load_yf(args.out, range(n_seeds + 1, 100))
    if len(yf) < n_seeds:
        print(f"the seeds 1-{n_seeds} are not all done: run the campaign first", file=sys.stderr)
        return 2
    keys = sorted(
        k for k in ref[1] if not k.startswith(SKIP_PREFIXES) and all(k in r for r in yf.values())
    )
    rows = []
    for k in keys:
        r = [ref[s][k] for s in seeds]
        y = [yf[s][k] for s in seeds]
        mr, my = statistics.fmean(r), statistics.fmean(y)
        sr = statistics.stdev(r)
        near_zero = abs(mr) < 1 and abs(my) < 1
        if near_zero:
            a_ok = None
            z = None
        elif sr == 0:
            a_ok = my == mr
            z = None if my == mr else math.inf
        else:
            z = (my - mr) / sr
            a_ok = abs(my - mr) <= sr
        rows.append(
            {
                "metric": k,
                "family": family(k),
                "ref_mean": mr,
                "ref_std": sr,
                "yf_mean": my,
                "yf_std": statistics.stdev(y),
                "z": z,
                "a": a_ok,
                "p_mwu": mwu_p(r, y),
            }
        )
    scalar = [r for r in rows if r["family"] != "per_slot"]
    adj = holm([r["p_mwu"] for r in scalar])
    for r, p in zip(scalar, adj):
        r["p_holm"] = p
    slot_kinds = sorted({k.split("[")[0] for k in keys if k.startswith("per_slot.")})
    slots = []
    for kind in slot_kinds:
        rr = [ref[s][f"{kind}[{i}]"] for s in seeds for i in range(24)]
        yy = [yf[s][f"{kind}[{i}]"] for s in seeds for i in range(24)]
        beyond = sum(1 for r in rows if r["metric"].startswith(kind + "[") and r["a"] is False)
        slots.append({"kind": kind, "p_ks": ks_p(rr, yy), "slots_beyond_1sigma": beyond})
    adj = holm([s["p_ks"] for s in slots])
    for s, p in zip(slots, adj):
        s["p_holm"] = p
    a_fail = [r for r in scalar if r["a"] is False]
    a_total = sum(1 for r in scalar if r["a"] is not None)
    b_fail = [r for r in scalar if r.get("p_holm", 1) < ALPHA] + [
        s for s in slots if s["p_holm"] < ALPHA
    ]
    supp = []
    if extra:
        for r in scalar:
            vals = [flat_run[r["metric"]] for flat_run in extra.values() if r["metric"] in flat_run]
            if not vals:
                continue
            allv = vals + [yf[s][r["metric"]] for s in seeds]
            m = statistics.fmean(allv)
            supp.append(
                {
                    "metric": r["metric"],
                    "yf_mean_all": m,
                    "z_vs_ref": (
                        (m - r["ref_mean"]) / r["ref_std"]
                        if r["ref_std"] and abs(r["ref_mean"]) >= 1
                        else None
                    ),
                }
            )
    result = {
        "seeds": list(seeds),
        "extra_seeds": sorted(extra),
        "metrics_compared": len(scalar),
        "a_fail": [r["metric"] for r in a_fail],
        "b_fail": [r.get("metric", r.get("kind")) for r in b_fail],
        "rows": scalar,
        "slots": slots,
        "supplementary": supp,
        "criterion_a_met": not a_fail,
        "criterion_b_met": not b_fail,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=1, default=str))
    lines = [
        f"metrics compared: {len(scalar)} (scalar and per-day), {len(slots)} per-slot profiles",
        f"(a) |mean_YF - mean_ref| <= 1 sigma_ref: {'met' if not a_fail else 'NOT met'} "
        f"({len(a_fail)} of {a_total} outside), seeds per stack: {n_seeds}",
        f"(b) Mann-Whitney / KS, Holm, alpha {ALPHA}: {'met' if not b_fail else 'NOT met'} "
        f"(smallest possible p with {n_seeds} v {n_seeds} seeds: {min(r['p_mwu'] for r in scalar):.2g})",
    ]
    for r in a_fail:
        lines.append(
            f"  outside: {r['metric']}  ref {r['ref_mean']:.4g} (sd {r['ref_std']:.3g})  YF {r['yf_mean']:.4g}  z={r['z']:.2f}"
        )
    if args.md:
        Path(args.md).write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if (not a_fail and not b_fail) else 1


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("action", choices=["run", "report"])
    p.add_argument("--out", required=True)
    p.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--extra-seeds", type=int, default=0)
    p.add_argument("--k", type=int, default=3, help="seeds per stack in report")
    p.add_argument(
        "--ref-runs",
        help="folder of reference runs (tools/run_baseline.py --out) with seeds 1..k, Admin row left out; without it the baseline JSON (3 seeds, Admin counted)",
    )
    p.add_argument("--json")
    p.add_argument("--md")
    args = p.parse_args(argv)
    return run(args) if args.action == "run" else report(args)


if __name__ == "__main__":
    sys.exit(main())
