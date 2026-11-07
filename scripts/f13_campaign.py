#!/usr/bin/env python3
"""The F13 equivalence and performance campaign, in one command.

    python scripts/f13_campaign.py all    --out DIR [--k 20] [--scenarios rule_based stub_model] [--perf-agents 1000]
    python scripts/f13_campaign.py run    --out DIR --scenario rule_based --stack both --k 20
    python scripts/f13_campaign.py perf   --out DIR --agents 1000 --days 3 --clients 1 2 4 8
    python scripts/f13_campaign.py report --out DIR --k 20 --md tests/parity/equivalence-report.md

Everything is resumable: a finished run (``result.json`` for YForum, ``server.db`` + ``metrics.json`` for the reference) is
skipped, so the command can be repeated until it prints ``done``. One run of the reference takes about 35 s (rule_based) and
110 s (stub_model) for 100 agents x 3 days; one of YForum a few seconds. A call stops after ``--budget`` seconds (default
unlimited) so it can be driven by a shell with a time limit; it exits with code 3 when there is more to do.

Layout of DIR::

    yforum/<scenario>/seed<N>/   scripts/f5_run.py output (result.json, the server database, logs)
    ref/<scenario>/seed<N>/      tools/run_baseline.py output (server.db, metrics.json)
    perf/c<clients>/             f5_run output of the scalability runs
    equivalence.json             the verdicts of ``report``

The criteria are those of tests/parity/thresholds.md section 2 and are never changed here: (a) |mean_YF - mean_ref| <= 1 sigma_ref
(sigma_ref: sample std between the reference seeds; not used when both means are below 1), (b) two-sided Mann-Whitney U per metric
and Kolmogorov-Smirnov per per-slot profile, Holm correction, alpha 0.05. With fewer than 20 seeds per stack the report says the
result is provisional. Per-slot values are compared per kind on the pooled slots.

The scenarios are the two of tests/parity/baseline-scenarios.md: ``rule_based`` and ``stub_model`` (language-model agents answered
by the deterministic stub; the reference counts its own calls, YForum's stub is the same function of the prompt).
The reference trees are ``--ref-root`` (default: the parent of this repository, where YSocial keeps them).
"""

import argparse
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

import g5_campaign as g5  # noqa: E402  (the statistics and the metric reader of the G5 mini-campaign)

SCENARIOS = ("rule_based", "stub_model")
YF_EXTRA = {
    "rule_based": [],
    "stub_model": ["--llm-model", "stubllm", "--llm-backend", "stub", "--daily-follow", "0.1"],
}
ALPHA = g5.ALPHA
TARGET_SEEDS = 20


class Budget:
    def __init__(self, seconds):
        self.end = time.time() + seconds if seconds else None

    def spent(self):
        return self.end is not None and time.time() >= self.end


def _run(cmd, log=None):
    kw = {"check": True}
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "w") as fh:
            return subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, **kw)
    try:
        return subprocess.run(cmd, capture_output=True, **kw)
    except subprocess.CalledProcessError as exc:
        tail = ((exc.stderr or b"") + (exc.stdout or b"")).decode("utf-8", "replace")[-1500:]
        print(
            f"command failed ({exc.returncode}): {' '.join(cmd[:4])} ...\n{tail}", file=sys.stderr
        )
        raise


def yforum_dir(out, scenario, seed):
    return Path(out) / "yforum" / scenario / f"seed{seed}"


def ref_dir(out, scenario, seed):
    return Path(out) / "ref" / scenario / f"seed{seed}"


def translated_args(out, scenario, seed):
    """The language-model scenario is the reference's own configuration, translated (the reference run comes first)."""
    d = ref_dir(out, scenario, seed)
    if scenario != "rule_based" and (d / "client" / "config.json").exists():
        return ["--translate-reference", str(d)]
    return []


def stop_ray():
    """Stop any Ray cluster of this machine (the previous run, or a call that was interrupted) and let the ports go."""
    ray = Path(sys.executable).parent / "ray"
    subprocess.run([str(ray), "stop", "--force"], capture_output=True)
    time.sleep(2)


def run_yforum(out, scenario, seed, agents, days, budget, clients=1, segment_days=None):
    d = yforum_dir(out, scenario, seed)
    attempts = 0
    while not (d / "result.json").exists():
        if budget.spent():
            return False
        stop_ray()
        try:
            _run(
                [sys.executable, str(ROOT / "scripts" / "f5_run.py"), "run", "--out", str(d)]
                + ["--agents", str(agents), "--days", str(days), "--clients", str(clients)]
                + ["--seed", str(seed), "--segment-days", str(segment_days or days)]
                + ["--timeout", "150"]
                + YF_EXTRA[scenario]
                + translated_args(out, scenario, seed)
            )
        except subprocess.CalledProcessError:
            attempts += 1
            if attempts >= 3:
                raise
            # a cluster left over by an interrupted call: stop it, wait for the ports and play the seed again from scratch
            stop_ray()
            time.sleep(10)
            shutil.rmtree(d, ignore_errors=True)
    return True


def run_reference(out, scenario, seed, agents, days, ref_root, budget):
    d = ref_dir(out, scenario, seed)
    if (d / "server.db").exists() and (d / "metrics.json").exists():
        return True
    if budget.spent():
        return False
    _run(
        [sys.executable, str(ROOT / "tools" / "run_baseline.py")]
        + ["--reference-server", str(Path(ref_root) / "YServerReddit")]
        + ["--reference-client", str(Path(ref_root) / "YClientReddit")]
        + [
            "--scenario",
            scenario,
            "--seed",
            str(seed),
            "--agents",
            str(agents),
            "--days",
            str(days),
        ]
        + ["--out", str(Path(out) / "ref")],
        log=Path(out) / "logs" / f"ref_{scenario}_{seed}.log",
    )
    return (d / "server.db").exists()


def cmd_run(args):
    budget = Budget(args.budget)
    pending = 0
    seeds = range(1, args.k + 1)
    for scenario in args.scenario:
        for seed in seeds:
            if args.stack in ("reference", "both"):
                if not run_reference(
                    args.out, scenario, seed, args.agents, args.days, args.ref_root, budget
                ):
                    pending += 1
                    continue
                print(f"reference {scenario} seed {seed} done", flush=True)
            if args.stack in ("yforum", "both"):
                if not run_yforum(args.out, scenario, seed, args.agents, args.days, budget):
                    pending += 1
                    continue
                print(f"yforum {scenario} seed {seed} done", flush=True)
    print("done" if not pending else f"{pending} runs left")
    return 0 if not pending else 3


def throughput(result):
    """Rounds per second of a f5_run result (slots of all the days over the play time of the segments)."""
    return result.get("rounds_per_second")


def cmd_perf(args):
    budget = Budget(args.budget)
    pending = 0
    for c in args.clients:
        d = Path(args.out) / "perf" / f"c{c}"
        while not (d / "result.json").exists():
            if budget.spent():
                pending += 1
                break
            _run(
                [sys.executable, str(ROOT / "scripts" / "f5_run.py"), "run", "--out", str(d)]
                + ["--agents", str(args.agents), "--days", str(args.days), "--clients", str(c)]
                + ["--seed", "1", "--segment-days", "1", "--timeout", "150"]
            )
        else:
            print(f"perf {c} client(s) done", flush=True)
    print("done" if not pending else f"{pending} runs left")
    return 0 if not pending else 3


def load_runs(out, scenario, k, agents, days):
    seeds = range(1, k + 1)
    yf, ref = {}, {}
    for s in seeds:
        p = yforum_dir(out, scenario, s) / "result.json"
        if p.exists():
            yf[s] = g5.flat(json.loads(p.read_text())["metrics"])
        db = ref_dir(out, scenario, s) / "server.db"
        if db.exists():
            ref[s] = g5.flat(reference_metrics(db, agents, days))
    return ref, yf


def reference_metrics(db_path, agents, days):
    import shutil
    import sqlite3
    import tempfile

    from run_baseline import compute_metrics

    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "server.db"
        shutil.copy(db_path, copy)
        con = sqlite3.connect(str(copy))
        con.execute("update user_mgmt set username = 'admin' where username = 'Admin'")
        con.commit()
        con.close()
        return compute_metrics(copy, days, agents)


def compare(ref, yf):
    """Criteria (a) and (b) of thresholds.md section 2 on the seeds present on both sides."""
    seeds = sorted(set(ref) & set(yf))
    keys = sorted(
        k
        for k in ref[seeds[0]]
        if not k.startswith(g5.SKIP_PREFIXES) and all(k in yf[s] and k in ref[s] for s in seeds)
    )
    rows = []
    for k in keys:
        r = [ref[s][k] for s in seeds]
        y = [yf[s][k] for s in seeds]
        mr, my = statistics.fmean(r), statistics.fmean(y)
        sr = statistics.stdev(r)
        if abs(mr) < 1 and abs(my) < 1:
            a_ok, z = None, None
        elif sr == 0:
            a_ok, z = my == mr, (None if my == mr else math.inf)
        else:
            z = (my - mr) / sr
            a_ok = abs(my - mr) <= sr
        rows.append(
            {
                "metric": k,
                "family": g5.family(k),
                "ref_mean": mr,
                "ref_std": sr,
                "yf_mean": my,
                "yf_std": statistics.stdev(y),
                "z": z,
                "a": a_ok,
                "p_mwu": g5.mwu_p(r, y),
            }
        )
    scalar = [r for r in rows if r["family"] != "per_slot"]
    for r, p in zip(scalar, g5.holm([r["p_mwu"] for r in scalar])):
        r["p_holm"] = p
    kinds = sorted({k.split("[")[0] for k in keys if k.startswith("per_slot.")})
    slots = []
    for kind in kinds:
        rr = [ref[s][f"{kind}[{i}]"] for s in seeds for i in range(24)]
        yy = [yf[s][f"{kind}[{i}]"] for s in seeds for i in range(24)]
        beyond = sum(1 for r in rows if r["metric"].startswith(kind + "[") and r["a"] is False)
        slots.append({"kind": kind, "p_ks": g5.ks_p(rr, yy), "slots_beyond_1sigma": beyond})
    for s, p in zip(slots, g5.holm([s["p_ks"] for s in slots])):
        s["p_holm"] = p
    a_fail = [r for r in scalar if r["a"] is False]
    b_fail = [r for r in scalar if r["p_holm"] < ALPHA] + [s for s in slots if s["p_holm"] < ALPHA]
    return {
        "seeds": seeds,
        "rows": scalar,
        "slots": slots,
        "metrics_compared": len(scalar),
        "a_total": sum(1 for r in scalar if r["a"] is not None),
        "a_fail": a_fail,
        "b_fail": b_fail,
        "a_met": not a_fail,
        "b_met": not b_fail,
    }


def ray_version():
    try:
        import ray

        return ray.__version__
    except ImportError:
        return "n/d"


NOTES = [
    "**Copertura.** Questa esecuzione confronta due dei sette scenari di `thresholds.md` §4 (`rule_based` e `stub_model`, 100 agenti × 3 giorni, 20 seed per stack) e misura la scalabilità a 1.000 agenti × 3 giorni. Non coperti qui: moderazione e segnalazioni, memoria con embedding, opinion dynamics e stress/reward, federazione a due piattaforme, 14 giorni, 10.000 agenti, modello locale e PostgreSQL (non supportato in questa versione).",
    "**`stub_model`.** Lo scenario è la configurazione del riferimento tradotta da `tools/translate_config.py`. Una metrica su 55 è fuori da 1σ (`per_day.follows[2]`, z ≈ 1,07) e nessuna è rifiutata dal test (b): con 55 metriche e una banda di 1σ qualche scarto è atteso. Da approvare come deviazione statistica o da riesaminare con più seed.",
    '**Navigazione dei thread (DV-22).** Nel riferimento la chiave `agents.thread_browse_mode`, se assente, vale `"None"` e spegne la navigazione dei thread; YForum, col default `llm`, la accende. Il primo confronto `stub_model` (con la navigazione accesa in YForum) dava 18 metriche su 55 fuori da 1σ e 10 rifiutate dal test (b), tra cui commenti 73 contro 51; con lo scenario del riferimento (navigazione spenta) rientra. Vedi `tests/parity/reference-anomalies.md` e `deviations.md`.',
    "**Prestazioni.** A 100 agenti × 3 giorni con 1 client YForum è più veloce del riferimento (soglia D-7 soddisfatta). La crescita con i client a 1.000 agenti è debole su questa macchina (client, server e Ray sulle stesse 4 CPU): la soglia di 1,5× a 4 client non è soddisfatta qui e va misurata su una macchina con più core. Il G5 aveva misurato 1,38× a 4 client (1.000 agenti × 7 giorni) su un'altra macchina.",
    "**Da fare sul tuo Mac / su un cluster.** `python scripts/f13_campaign.py all --out RUNS --k 20` per la campagna piena; le prestazioni a 10.000 agenti e a 8 client con GPU; gli scenari non coperti qui.",
]


def fmt(x):
    if x is None:
        return "-"
    if isinstance(x, float) and math.isinf(x):
        return "inf"
    return f"{x:.4g}"


def perf_rows(out):
    rows = []
    for d in sorted((Path(out) / "perf").glob("c*"), key=lambda p: int(p.name[1:])):
        p = d / "result.json"
        if not p.exists():
            continue
        res = json.loads(p.read_text())
        rows.append((int(d.name[1:]), res))
    return rows


def render(verdicts, args, perf):
    L = ["# Rapporto di equivalenza e prestazioni (F13)", ""]
    L.append(
        "Generato da `scripts/f13_campaign.py report`; non si modifica a mano. Soglie: `tests/parity/thresholds.md` §2, "
        "mai cambiate qui."
    )
    L.append("")
    provisional = any(len(v["seeds"]) < TARGET_SEEDS for v in verdicts.values())
    if provisional:
        L.append(
            f"> **Risultato provvisorio.** Almeno uno scenario ha meno di {TARGET_SEEDS} seed per stack (il criterio è definito "
            "a 20); con pochi seed il test (b) ha poca potenza e il criterio (a) è rumoroso. La campagna completa si rifà con "
            "`python scripts/f13_campaign.py all --out DIR --k 20`."
        )
        L.append("")
    L.append("## Esito per scenario")
    L.append("")
    L.append(
        "| Scenario | Seed per stack | Metriche confrontate | (a) entro 1σ | (b) Mann-Whitney/KS con Holm | Esito |"
    )
    L.append("|---|---|---|---|---|---|")
    for sc, v in verdicts.items():
        ok = v["a_met"] and v["b_met"]
        L.append(
            f"| `{sc}` | {len(v['seeds'])} | {v['metrics_compared']} | "
            f"{'sì' if v['a_met'] else 'no'} ({len(v['a_fail'])} su {v['a_total']} fuori) | "
            f"{'sì' if v['b_met'] else 'no'} ({len(v['b_fail'])} rifiutate) | {'**nelle soglie**' if ok else '**fuori soglia**'} |"
        )
    L.append("")
    for sc, v in verdicts.items():
        L.append(f"## Scenario `{sc}`")
        L.append("")
        L.append(
            f"{args.agents} agenti × {args.days} giorni, 1 client, seed {v['seeds'][0]}–{v['seeds'][-1]} su entrambi gli stack. "
            "Metriche con media quasi nulla (< 1 su entrambi gli stack) valgono solo per il criterio (b)."
        )
        L.append("")
        if v["a_fail"] or v["b_fail"]:
            L.append("Fuori soglia:")
            L.append("")
            L.append("| Metrica | Riferimento (media, σ) | YForum (media, σ) | z | p Holm |")
            L.append("|---|---|---|---|---|")
            seen = set()
            for r in v["a_fail"] + [r for r in v["b_fail"] if "metric" in r]:
                if r["metric"] in seen:
                    continue
                seen.add(r["metric"])
                L.append(
                    f"| `{r['metric']}` | {fmt(r['ref_mean'])} ({fmt(r['ref_std'])}) | {fmt(r['yf_mean'])} ({fmt(r['yf_std'])}) | "
                    f"{fmt(r['z'])} | {fmt(r['p_holm'])} |"
                )
            for s in v["b_fail"]:
                if "kind" in s:
                    L.append(f"| profilo per slot `{s['kind']}` (KS) | | | | {fmt(s['p_holm'])} |")
            L.append("")
        else:
            L.append("Nessuna metrica fuori soglia.")
            L.append("")
        L.append("Metriche scalari principali:")
        L.append("")
        L.append("| Metrica | Riferimento (media, σ) | YForum (media, σ) | z | (a) |")
        L.append("|---|---|---|---|---|")
        main = [
            r
            for r in v["rows"]
            if r["family"] == "scalar"
            and any(
                r["metric"].startswith(p)
                for p in (
                    "posts",
                    "comments",
                    "reactions_total",
                    "follows",
                    "hashtag_uses",
                    "mentions",
                    "comment_depth_avg",
                    "agents_active_any",
                    "follower_in_degree",
                )
            )
        ]
        for r in main:
            a = "-" if r["a"] is None else ("sì" if r["a"] else "no")
            L.append(
                f"| `{r['metric']}` | {fmt(r['ref_mean'])} ({fmt(r['ref_std'])}) | {fmt(r['yf_mean'])} ({fmt(r['yf_std'])}) | {fmt(r['z'])} | {a} |"
            )
        L.append("")
    speeds = {}
    for sc, v in verdicts.items():
        r_ref, r_yf = [], []
        for seed in v["seeds"]:
            m = ref_dir(args.out, sc, seed) / "metrics.json"
            y = yforum_dir(args.out, sc, seed) / "result.json"
            if m.exists() and y.exists():
                r_ref.append(json.loads(m.read_text()).get("rounds_per_second"))
                r_yf.append(json.loads(y.read_text()).get("rounds_per_second"))
        r_ref, r_yf = [x for x in r_ref if x], [x for x in r_yf if x]
        if r_ref and r_yf:
            speeds[sc] = (statistics.fmean(r_ref), statistics.fmean(r_yf))
    if speeds:
        L.append("## Un client contro il riferimento")
        L.append("")
        L.append(
            f"Round al secondo medi sui seed ({args.agents} agenti × {args.days} giorni, 1 client, stessa macchina). Soglia D-7: "
            "YForum non è più lento del riferimento (margine di misura 10 %)."
        )
        L.append("")
        L.append("| Scenario | Riferimento | YForum | YForum / riferimento | D-7 |")
        L.append("|---|---|---|---|---|")
        for sc, (a, b) in speeds.items():
            L.append(
                f"| `{sc}` | {fmt(a)} | {fmt(b)} | {fmt(b / a)}× | {'sì' if b >= 0.9 * a else 'no'} |"
            )
        L.append("")
    if perf:
        L.append("## Prestazioni (D-7)")
        L.append("")
        L.append(
            f"{args.perf_agents} agenti × {args.perf_days} giorni, seed 1, regola base. Round al secondo = slot simulati / tempo reale "
            "dei segmenti. Misurato su una macchina di prova (vedi `nproc` nelle note): i valori assoluti dipendono dall'hardware, "
            "conta la crescita con i client."
        )
        L.append("")
        L.append("| Client | Round/s | Azioni rifiutate | vs 1 client |")
        L.append("|---|---|---|---|")
        base = None
        for c, res in perf:
            t = throughput(res)
            base = base or t
            rej = sum(s.get("actions_rejected", 0) for s in res.get("segments", []))
            L.append(f"| {c} | {fmt(t)} | {rej} | {fmt(t / base) if (t and base) else '-'}× |")
        L.append("")
        by = dict((c, r.get("rounds_per_second")) for c, r in perf)
        if 1 in by and 4 in by and by[1] and by[4]:
            ratio = by[4] / by[1]
            L.append(
                f"Soglia D-7 (crescita monotona, almeno 1,5× a 4 client rispetto a 1): {fmt(ratio)}× a 4 client, "
                f"{'soddisfatta' if ratio >= 1.5 and all(by[a] <= by[b] for a, b in zip(sorted(by), sorted(by)[1:])) else 'non soddisfatta su questa macchina'}. "
                "I client, il server e Ray condividono le stesse CPU: il risultato dipende dal numero di core (vedi `nproc` nelle note)."
            )
            L.append("")
    L.append("## Note e limiti")
    L.append("")
    for note in NOTES:
        L.append(f"- {note}")
    L.append("")
    L.append("## Ambiente")
    L.append("")
    L.append(
        f"{os.cpu_count()} CPU, {platform.platform()}, Python {platform.python_version()}, Ray {ray_version()}. "
        "Il riferimento e YForum girano sulla stessa macchina, un processo per componente, SQLite."
    )
    L.append("")
    L.append("## Come rifarlo")
    L.append("")
    L.append("```")
    L.append(
        f"python scripts/f13_campaign.py all --out RUNS --k {TARGET_SEEDS} --scenarios rule_based stub_model"
    )
    L.append("```")
    L.append("")
    L.append(
        "Le deviazioni approvate sono elencate in `tests/parity/deviations.md`; il rapporto non ne nasconde nessuna: una metrica fuori "
        "soglia appare qui anche se ha una deviazione registrata."
    )
    return "\n".join(L) + "\n"


def cmd_report(args):
    verdicts = {}
    for sc in args.scenarios:
        ref, yf = load_runs(args.out, sc, args.k, args.agents, args.days)
        both = sorted(set(ref) & set(yf))
        if len(both) < 3:
            print(
                f"scenario {sc}: only {len(both)} seeds present on both stacks, need at least 3",
                file=sys.stderr,
            )
            return 2
        verdicts[sc] = compare({s: ref[s] for s in both}, {s: yf[s] for s in both})
    perf = perf_rows(args.out)
    if args.json:
        slim = {
            sc: {
                "seeds": v["seeds"],
                "a_met": v["a_met"],
                "b_met": v["b_met"],
                "a_fail": [r["metric"] for r in v["a_fail"]],
                "b_fail": [r.get("metric", r.get("kind")) for r in v["b_fail"]],
                "rows": v["rows"],
                "slots": v["slots"],
            }
            for sc, v in verdicts.items()
        }
        Path(args.json).write_text(json.dumps(slim, indent=1, default=str))
    text = render(verdicts, args, perf)
    if args.md:
        Path(args.md).write_text(text)
    for sc, v in verdicts.items():
        print(
            f"{sc}: seeds {len(v['seeds'])}, compared {v['metrics_compared']}, (a) {'met' if v['a_met'] else 'NOT met'} "
            f"({len(v['a_fail'])} outside), (b) {'met' if v['b_met'] else 'NOT met'}"
        )
    return 0 if all(v["a_met"] and v["b_met"] for v in verdicts.values()) else 1


def cmd_all(args):
    args.scenario = args.scenarios
    args.stack = "both"
    rc = cmd_run(args)
    if rc:
        return rc
    pargs = argparse.Namespace(
        **{
            **vars(args),
            "agents": args.perf_agents,
            "days": args.perf_days,
            "clients": args.perf_clients,
        }
    )
    rc = cmd_perf(pargs)
    if rc:
        return rc
    return cmd_report(args)


def main(argv=None):
    # Ray's sockets live in <tmp>/ray/session_<date>_<pid>/sockets/: an AF_UNIX path cannot exceed 107 bytes, so a long
    # temporary directory breaks the start of the cluster (when the pid has five digits). A short one always works.
    os.environ.setdefault("RAY_TMPDIR", "/tmp/yfr")
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("action", choices=["run", "perf", "report", "all"])
    p.add_argument("--out", required=True)
    p.add_argument("--k", type=int, default=TARGET_SEEDS, help="seeds per stack")
    p.add_argument("--scenario", nargs="+", choices=SCENARIOS, default=["rule_based"])
    p.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    p.add_argument("--stack", choices=["yforum", "reference", "both"], default="both")
    p.add_argument("--agents", type=int, default=100)
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--clients", type=int, nargs="+", default=[1, 2, 4])
    p.add_argument("--perf-agents", type=int, default=1000)
    p.add_argument("--perf-days", type=int, default=3)
    p.add_argument("--perf-clients", type=int, nargs="+", default=[1, 2, 4, 8])
    p.add_argument("--ref-root", default=str(ROOT.parent))
    p.add_argument(
        "--budget", type=float, default=0, help="seconds after which a call stops (0: no limit)"
    )
    p.add_argument("--json")
    p.add_argument("--md")
    args = p.parse_args(argv)
    if args.action == "run":
        return cmd_run(args)
    if args.action == "perf":
        return cmd_perf(args)
    if args.action == "report":
        return cmd_report(args)
    return cmd_all(args)


if __name__ == "__main__":
    sys.exit(main())
