#!/usr/bin/env python3
"""A World Simulation of two platforms: YForum and a second one (YSimulator at its frozen commit), federated by the
coordinator of the SDK ``ysocial_federation`` (repository YFederation), rule-based agents (no model, no network).

Both members play the SAME 100 people (usernames ``u001``..``u100``, global ids 1..100, bound by username, INV-17) for
``--days`` days of 24 slots; every agent that posts may cross-post (``crosspost.mode = agent_action``, propensity
``--propensity``), so the cross-posts travel in both directions. The whole run (coordinator, two servers, two clients) fits in one
call of a few tens of seconds (100 agents, 3 days: about 25 s), so there are no segments: a run that is cut before both
clients finish (``--timeout``, default 170 s) is NOT resumed (a member that is stopped half a day resumes at a day the
coordinator has already passed, and a member that has finished cannot say hello again): the folder is discarded and the run
starts again.

    python scripts/federation_world_run.py run --out DIR [--agents 100] [--days 3] [--timeout 170] [--propensity 0.5]
    python scripts/federation_world_run.py status --out DIR
    python scripts/federation_world_run.py report --out DIR

State is in ``<out>/world_state.json``; the report (what the coordinator carried, what each member materialised, the
checks) in ``<out>/world_report.json``. Needs the SDK (``YFORUM_REF_ROOT/YFederation``) and the checkout of YSimulator:
without them it exits with code 3 and says so (the federation is optional).
"""

import argparse
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REF = Path(os.environ.get("YFORUM_REF_ROOT") or REPO.parent)
SDK = REF / "YFederation"
SIM = REF / "YSimulator"
SEED = 7
MEMBERS = {"forum": "forum", "hpc": "microblogging"}
SHORT = {"forum": "f", "hpc": "h"}


def missing():
    return [str(p) for p in (SDK / "ysocial_federation", SIM / "run_server.py") if not p.exists()]


def _env(out, member, extra_path=()):
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(
        NO_PROXY="127.0.0.1,localhost",
        RAY_AUTH_MODE="disabled",
        PYTHONHASHSEED="0",
        RAY_TMPDIR=f"/tmp/ywr_{SHORT.get(member, 'c')}_{hashlib.sha1(str(out).encode()).hexdigest()[:6]}",
        FEDERATION_FOLDER=str(out / "fed"),
        FEDERATION_MEMBER=member,
    )
    env["PYTHONPATH"] = os.pathsep.join(
        [*map(str, extra_path), str(SDK), env.get("PYTHONPATH", "")]
    ).strip(os.pathsep)
    return env


def prepare(out, args):
    out.mkdir(parents=True, exist_ok=True)
    (out / "fed").mkdir(exist_ok=True)
    people = json.loads((SIM / "example/llm_population_100/agent_population.json").read_text())
    agents = [a for a in people["agents"] if not a.get("is_page")][: args.agents]
    names = []
    for i, a in enumerate(agents, 1):
        a["username"] = f"u{i:03d}"
        a["email"] = f"u{i:03d}@world.local"
        a["llm"] = False
        names.append(a["username"])
    people["agents"] = agents
    pop = json.dumps(people)  # the file of YSimulator, as it is
    # coordinator
    rows = [
        {"global_agent_id": str(i), "member": m, "username": u, "eligible": True}
        for i, u in enumerate(names, 1)
        for m in MEMBERS
    ]
    (out / "fed/federation.json").write_text(
        json.dumps(
            {
                "federation_id": 1,
                "seed": SEED,
                "members": [{"member": m, "exp_id": m, "platform": p} for m, p in MEMBERS.items()],
                "identity": rows,
                "membership": {"initial": "all"},
                "crosspost": {"mode": "agent_action"},
            }
        )
    )
    section = lambda m: {  # noqa: E731
        "enabled": True,
        "member": m,
        "federation_id": 1,
        "crosspost_mode": "agent_action",
        "bindings_file": str(out / f"{m}_bindings.db"),
        "coordinator_file": str(out / "fed/federation_coordinator.json"),
        "token_file": str(out / "fed/federation.token"),
    }
    client = {
        "enabled": True,
        "crosspost_mode": "agent_action",
        "crosspost_propensity": args.propensity,
        "seed": args.seed,
    }
    # YForum
    forum = out / "forum"
    forum.mkdir(exist_ok=True)
    for (
        a
    ) in agents:  # the recommenders of the forum have their own names: the forum takes its defaults
        a.pop("recsys_type", None)
        a.pop("frecsys_type", None)
    (forum / "population.json").write_text(json.dumps(people))
    fsection = section("forum")
    fsection["topic_migration"] = True
    (forum / "server_config.json").write_text(
        json.dumps(
            {
                "server_name": "orchestrator_server",
                "namespace": "world_forum",
                "min_to_start": 1,
                "seed": args.seed,
                "timeout_seconds": 120,
                "database": {"type": "sqlite", "sqlite": {"filename": "database_server.db"}},
                "simulation": {"num_slots_per_day": 24},
                "logging": {"enable_console_log": False},
                "federation": fsection,
            },
            indent=2,
        )
    )
    (forum / "client_1.json").write_text(
        json.dumps(
            {
                "client_name": "client_1",
                "mode": "rule_based",
                "num_days": args.days,
                "seed": args.seed,
                "population": {"file": "population.json"},
                "simulation": {
                    "name": "world",
                    "starting_agents": len(names),
                    "actions_likelihood": {
                        "post": 0.2,
                        "comment": 0.5,
                        "read": 0.2,
                        "search": 0.1,
                        "image": 0.0,
                        "share_link": 0.0,
                    },
                },
                "agents": {"llm_agents": [None], "probability_of_daily_follow": 0.0},
                "logging": {"enable_console_log": False},
                "federation": client,
            },
            indent=2,
        )
    )
    # YSimulator
    work = out / "hpc"
    ignore = shutil.ignore_patterns(".git", "__pycache__", "*.db", "*.log", "runs")
    shutil.copytree(SIM, work, ignore=ignore, dirs_exist_ok=True)
    exp = work / "runs" / "world"
    exp.mkdir(parents=True, exist_ok=True)
    src = work / "example/llm_population_100"
    for name in ("simulation_config.json", "server_config.json", "prompts.json"):
        shutil.copy(src / name, exp / name)
    (exp / "agent_population.json").write_text(pop)
    cfg = json.loads((exp / "simulation_config.json").read_text())
    cfg["simulation"]["num_days"] = args.days
    cfg["simulation"]["agent_archetypes"]["enabled"] = False
    cfg["simulation"]["barrier_poll_seconds"] = 0.2
    cfg["federation"] = client
    (exp / "simulation_config.json").write_text(json.dumps(cfg))
    scfg = json.loads((exp / "server_config.json").read_text())
    scfg["federation"] = section("hpc")
    (exp / "server_config.json").write_text(json.dumps(scfg))
    state = {
        "days": args.days,
        "agents": len(names),
        "timeout": args.timeout,
        "finished": False,
        "segments": [],
    }
    (out / "world_state.json").write_text(json.dumps(state, indent=2))
    return state


def _spawn(argv, cwd, env, log, procs):
    handle = open(log, "a")
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True
    )
    procs.append(proc)
    return proc


def _stop(procs):
    for proc in procs:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
    deadline = time.monotonic() + 15
    for proc in procs:
        try:
            proc.wait(max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass


def _wait_file(path, proc, seconds, what):
    deadline = time.monotonic() + seconds
    while not path.exists():
        if proc.poll() is not None:
            raise RuntimeError(f"{what} exited early (code {proc.returncode})")
        if time.monotonic() > deadline:
            raise RuntimeError(f"{what} not ready")
        time.sleep(0.2)


def run_segment(out, state):
    days = state["days"]
    py = sys.executable
    logs = out / "logs"
    logs.mkdir(exist_ok=True)
    procs, clients = [], {}
    start = time.time()
    coord_file = out / "fed/federation_coordinator.json"
    coord_file.unlink(missing_ok=True)
    stubs = SDK / "tools/golden_run/stubs"
    forum, hpc = out / "forum", out / "hpc"
    exp = hpc / "runs/world"
    try:
        coord = _spawn(
            [py, "-m", "ysocial_federation.coordinator", "--folder", str(out / "fed")],
            out / "fed",
            _env(out, "coordinator"),
            logs / "coordinator.log",
            procs,
        )
        _wait_file(coord_file, coord, 30, "the coordinator")
        time.sleep(0.2)
        for folder in (forum, exp):
            for marker in ("ray_config.temp", "ray_namespace.temp", "ray_ready.temp"):
                (folder / marker).unlink(missing_ok=True)
        fenv, henv = _env(out, "forum", [REPO]), _env(out, "hpc", [stubs])
        fserver = _spawn(
            [py, "run_server.py", "--config", str(forum)],
            REPO,
            fenv,
            logs / "forum_server.log",
            procs,
        )
        hserver = _spawn(
            [py, "run_server.py", "--config", "runs/world"],
            hpc,
            henv,
            logs / "hpc_server.log",
            procs,
        )
        _wait_file(forum / "ray_ready.temp", fserver, 150, "the forum server")
        _wait_file(exp / "ray_ready.temp", hserver, 150, "the YSimulator server")
        cfg = json.loads((forum / "client_1.json").read_text())
        cfg["num_days"] = days
        (forum / "client_1.json").write_text(json.dumps(cfg, indent=2))
        scfg = json.loads((exp / "simulation_config.json").read_text())
        scfg["simulation"]["num_days"] = days
        (exp / "simulation_config.json").write_text(json.dumps(scfg))
        clients["forum"] = _spawn(
            [py, "run_client.py", "--config", str(forum), "--client-config", "client_1.json"],
            REPO,
            fenv,
            logs / "forum_client.log",
            procs,
        )
        clients["hpc"] = _spawn(
            [
                py,
                "run_client.py",
                "--config",
                "runs/world",
                "--agents",
                "runs/world/agent_population.json",
                "--prompts",
                "runs/world/prompts.json",
            ],
            hpc,
            henv,
            logs / "hpc_client.log",
            procs,
        )
        end = time.time() + float(state["timeout"])
        while time.time() < end and any(p.poll() is None for p in clients.values()):
            time.sleep(0.5)
        done = all(p.poll() == 0 for p in clients.values())
        failed = {m: p.returncode for m, p in clients.items() if p.poll() not in (None, 0)}
    finally:
        _stop(procs)
    return {"days": days, "done": done, "failed": failed, "seconds": round(time.time() - start, 1)}


def analyse(out):
    report = {"coordinator": {}, "members": {}, "checks": {}}
    db = sqlite3.connect(out / "fed/federation.db")
    events = dict(
        db.execute("SELECT kind, count(*) FROM federation_event GROUP BY kind").fetchall()
    )
    sent = {
        f"{s}->{t}": n
        for s, t, n in db.execute(
            "SELECT source_member, target_member, count(*) FROM federation_message WHERE payload_type='crosspost.v1' GROUP BY 1,2"
        )
    }
    delayed = db.execute(
        "SELECT count(*) FROM federation_message WHERE deliver_at_tick != tick_emitted + 1"
    ).fetchone()[0]
    members = {
        r[0]: {"status": r[1], "last_ready_tick": r[2]}
        for r in db.execute("SELECT member, status, last_ready_tick FROM federation_member")
    }
    report["coordinator"] = {"events": events, "crossposts_carried": sent, "members": members}
    dbs = {
        "forum": out / "forum/database_server.db",
        "hpc": out / "hpc/runs/world/database_server.db",
    }
    refs = {}
    for member, path in dbs.items():
        con = sqlite3.connect(path)
        rows = con.execute("SELECT local_kind, count(*) FROM federation_ref GROUP BY 1").fetchall()
        ids = [r[0] for r in con.execute("SELECT fed_msg_id FROM federation_ref")]
        posts = con.execute("SELECT count(*) FROM post").fetchone()[0]
        report["members"][member] = {
            "posts": posts,
            "materialised": dict(rows),
            "duplicated_refs": len(ids) - len(set(ids)),
        }
        refs[member] = sum(n for _, n in rows)
    report["checks"] = {
        "crossposts_both_directions": all(sent.get(k, 0) > 0 for k in ("forum->hpc", "hpc->forum")),
        "materialised_both_platforms": all(v > 0 for v in refs.values()),
        "inv02_violations": events.get("inv02_violation", 0),
        "inv04_deliveries_not_one_tick_after_emission": delayed,
        "inv05_duplicated_references": sum(
            m["duplicated_refs"] for m in report["members"].values()
        ),
    }
    report["checks"]["ok"] = (
        report["checks"]["crossposts_both_directions"]
        and report["checks"]["materialised_both_platforms"]
        and not report["checks"]["inv02_violations"]
        and not report["checks"]["inv04_deliveries_not_one_tick_after_emission"]
        and not report["checks"]["inv05_duplicated_references"]
    )
    (out / "world_report.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("run", "status", "report"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--agents", type=int, default=100)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=170)
    ap.add_argument("--propensity", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    lack = missing()
    if lack:
        print(
            "the federation SDK or YSimulator is not available: " + ", ".join(lack), file=sys.stderr
        )
        return 3
    state_file = out / "world_state.json"
    if args.command == "report":
        print(json.dumps(analyse(out), indent=1, sort_keys=True))
        return 0
    if args.command == "status":
        print(state_file.read_text() if state_file.exists() else "{}")
        return 0
    state = json.loads(state_file.read_text()) if state_file.exists() else prepare(out, args)
    if state["finished"]:
        print("every day is done")
        return 0
    if state["segments"]:
        print(
            "the run was cut before it finished and is not resumed: use another --out",
            file=sys.stderr,
        )
        return 1
    result = run_segment(out, state)
    state["finished"] = bool(result["done"])
    state["segments"].append(result)
    state_file.write_text(json.dumps(state, indent=2))
    print(json.dumps(state, indent=2))
    if state["finished"]:
        print(json.dumps(analyse(out), indent=1, sort_keys=True))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
