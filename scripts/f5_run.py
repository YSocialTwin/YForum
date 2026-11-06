#!/usr/bin/env python3
"""Runs a rule-based YForum experiment (server and clients on a local Ray cluster) in resumable segments.

Each call to ``run`` plays at most ``--segment-days`` days and stops the cluster; the next call continues from the
database and the roster files (the restart-and-resume feature of the client), so an experiment can be played in
calls of a few minutes. State is in ``<out>/f5_state.json``; the result (metrics, fingerprint, timings) in
``<out>/result.json`` once every day is done.

    python scripts/f5_run.py run --out DIR --agents 1000 --days 7 --clients 2 --seed 1 [--segment-days 2]
    python scripts/f5_run.py status --out DIR

The scenario is the baseline of the reference (``docs/parity/baseline-scenarios.md``): the weights of ``post``, ``comment``,
``read`` and ``search`` of the reference, no image or link sharing, the other parameters at their reference defaults.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))

BASELINE_LIKELIHOOD = {
    "post": 0.2,
    "comment": 0.5,
    "read": 0.2,
    "search": 0.1,
    "image": 0.0,
    "share_link": 0.0,
}


def translated_client(client: dict, ref_dir: Path, agents: int, args) -> dict:
    """The client configuration of a run of the reference, translated by ``tools/translate_config.py`` (F2).

    ``ref_dir`` is a run folder of ``tools/run_baseline.py`` (``client/config.json`` and ``server_config.json``): the
    scenario of the equivalence campaign is then the reference's own, key by key. Only what belongs to this run is set
    on top: the client name, the seed, the days of the segment, the share of the agents and the stub backend.
    """
    import translate_config

    ref_client = json.loads((ref_dir / "client" / "config.json").read_text())
    ref_server = json.loads((ref_dir / "server_config.json").read_text())
    translated = translate_config.translate(ref_server, ref_client)["client"]
    translated.pop("servers", None)  # the stub backend answers in process
    translated.setdefault("simulation", {})["starting_agents"] = agents
    translated["client_name"] = client["client_name"]
    translated["mode"] = client["mode"]
    translated["num_days"] = 1
    translated["seed"] = client["seed"]
    translated["logging"] = client["logging"]
    translated["llm"] = client.get("llm", {"backend": args.llm_backend})
    translated.setdefault("agents", {})["llm_agents"] = client["agents"]["llm_agents"]
    if "thread_browse_mode" not in (ref_client.get("agents") or {}):
        # reference anomaly: without the key the reference computes str(None) = "None", which its own code reads as "off";
        # YForum's default is "llm". The scenario of the reference is the one that actually ran: no thread browsing.
        translated["agents"]["thread_browse_mode"] = "off"
    # a diagnostic hook: JSON merged into the agents section (e.g. YF_AGENT_OVERRIDES='{"thread_browse_mode": "off"}')
    translated["agents"].update(json.loads(os.environ.get("YF_AGENT_OVERRIDES", "{}")))
    return translated


def prepare(out: Path, args) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    server = {
        "server_name": "orchestrator_server",
        "namespace": f"forum_{args.seed}",
        "min_to_start": args.clients,
        "seed": args.seed,
        "timeout_seconds": 120,
        "database": {"type": "sqlite", "sqlite": {"filename": "database_server.db"}},
        "simulation": {"num_slots_per_day": 24},
        "logging": {"enable_console_log": False},
    }
    if getattr(
        args, "annotations", False
    ):  # F7: the annotation flags of the reference server (wsgi.py), sentiment and emotions
        server.update(sentiment_annotation=True, emotion_annotation=True)
        server["toxicity_annotation"] = bool(getattr(args, "toxicity", False))
    if getattr(args, "stress_reward", False):  # F8: stress/reward on the server and on the agents
        server["stress_reward"] = {"enabled": True}
    (out / "server_config.json").write_text(json.dumps(server, indent=2))
    per_client = [
        args.agents // args.clients + (1 if i < args.agents % args.clients else 0)
        for i in range(args.clients)
    ]
    for i in range(args.clients):
        client = {
            "client_name": f"client_{i + 1}",
            "mode": "llm" if args.llm_model else "rule_based",
            "num_days": 1,
            "seed": args.seed * 100 + i,
            "simulation": {
                "name": "f5",
                "starting_agents": per_client[i],
                "actions_likelihood": BASELINE_LIKELIHOOD,
            },
            "agents": {"llm_agents": [None], "probability_of_daily_follow": args.daily_follow},
            "logging": {"enable_console_log": False},
        }
        if args.llm_model:  # pilot of F6: language-model agents (docs/pilot.md)
            client["agents"]["llm_agents"] = [args.llm_model]
            client["simulation"]["emotion_annotation"] = bool(
                getattr(args, "client_emotions", False)
            )
            client["llm"] = {"backend": args.llm_backend}
            if args.llm_url:
                client["servers"] = {"llm": args.llm_url}
        if getattr(args, "stress_reward", False):
            client["stress_reward"] = {"enabled": True, "system": {"churn": {"enabled": True}}}
        if getattr(args, "opinions", False):
            client["simulation"]["opinion_dynamics"] = {
                "enabled": True,
                "model_name": "bounded_confidence",
                "parameters": {"epsilon": 0.5, "mu": 0.5, "theta": 0.1, "cold_start": "neutral"},
            }
        if args.follow_back:
            client["agents"].update(
                probability_of_secondary_follow=1.0, probability_of_follow_back=1.0
            )
        if getattr(args, "translate_reference", None):
            client = translated_client(client, Path(args.translate_reference), per_client[i], args)
        (out / f"client_{i + 1}.json").write_text(json.dumps(client, indent=2))
    state = {
        "days_done": 0,
        "days": args.days,
        "clients": args.clients,
        "agents": args.agents,
        "seed": args.seed,
        "segments": [],
    }
    (out / "f5_state.json").write_text(json.dumps(state, indent=2))
    return state


KEEP = ("snapshot", "logs", "f5_state.json")


def snapshot(out: Path) -> None:
    """Copy of the run folder before a segment: a segment killed half way is undone from it (the database is not rewound)."""
    target = out / "snapshot"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir()
    for item in out.iterdir():
        if item.name in KEEP:
            continue
        if item.is_dir():
            shutil.copytree(item, target / item.name)
        else:
            shutil.copy2(item, target / item.name)


def restore(out: Path) -> None:
    for item in list(out.iterdir()):
        if item.name in KEEP:
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    for item in (out / "snapshot").iterdir():
        if item.is_dir():
            shutil.copytree(item, out / item.name)
        else:
            shutil.copy2(item, out / item.name)


def wait_ready(out: Path, process, timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while not (out / "ray_ready.temp").exists():
        if process.poll() is not None:
            log = out / "server.log"
            tail = log.read_text(errors="replace")[-2000:] if log.exists() else "(no log)"
            raise RuntimeError(
                f"the server exited before it was ready (code {process.returncode}); end of {log}:\n{tail}"
            )
        if time.monotonic() > deadline:
            raise RuntimeError("the server was not ready in time")
        time.sleep(0.2)


def run_segment(out: Path, state: dict, days: int, timeout: float) -> dict:
    env = dict(os.environ, RAY_AUTH_MODE=os.environ.get("RAY_AUTH_MODE", "disabled"))
    for marker in ("ray_config.temp", "ray_namespace.temp", "ray_ready.temp"):
        (out / marker).unlink(missing_ok=True)
    started = time.time()
    server_log = open(out / "server.log", "w")
    server = subprocess.Popen(
        [sys.executable, "run_server.py", "--config", str(out)],
        cwd=REPO,
        env=env,
        stdout=server_log,
        stderr=subprocess.STDOUT,
    )
    clients = []
    try:
        wait_ready(out, server)
        ready = time.time()
        for i in range(state["clients"]):
            config = json.loads((out / f"client_{i + 1}.json").read_text())
            config["num_days"] = days
            (out / f"client_{i + 1}.json").write_text(json.dumps(config, indent=2))
            clients.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "run_client.py",
                        "--config",
                        str(out),
                        "--client-config",
                        f"client_{i + 1}.json",
                    ],
                    cwd=REPO,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            )
        outputs = []
        for client in clients:
            text, _ = client.communicate(timeout=max(1.0, timeout - (time.time() - started)))
            outputs.append((client.returncode, text))
        play = time.time() - ready
    finally:
        for client in clients:
            if client.poll() is None:
                client.kill()
        server.send_signal(signal.SIGTERM)
        try:
            server.wait(timeout=60)
        except subprocess.TimeoutExpired:
            server.kill()
        server_log.close()
    failed = [(code, text[-2000:]) for code, text in outputs if code != 0]
    if failed:
        raise RuntimeError(f"a client failed: {failed}")
    slots = days * 24
    summaries = [
        json.loads((out / f"client_summary_client_{i + 1}.json").read_text())
        for i in range(state["clients"])
    ]
    return {
        "days": days,
        "wall_seconds": round(time.time() - started, 2),
        "startup_seconds": round(ready - started, 2),
        "play_seconds": round(play, 2),
        "rounds_per_second": round(slots / play, 3) if play > 0 else None,
        "server_returncode": server.returncode,
        "actions_sent": sum(s.get("actions_sent", 0) for s in summaries),
        "actions_rejected": sum(s.get("actions_rejected", 0) for s in summaries),
    }


def finish(out: Path, state: dict) -> dict:
    import yforum_metrics as ym

    db = out / "database_server.db"
    initial = state["agents"]
    metrics = ym.compute_metrics(db, state["days"], initial)
    digest, counts, hashes = ym.fingerprint(db)
    play = sum(s["play_seconds"] for s in state["segments"])
    result = {
        "agents": state["agents"],
        "days": state["days"],
        "clients": state["clients"],
        "seed": state["seed"],
        "play_seconds": round(play, 2),
        "rounds_per_second": round(state["days"] * 24 / play, 3) if play else None,
        "segments": state["segments"],
        "fingerprint": digest,
        "row_counts": counts,
        "metrics": metrics,
    }
    (out / "result.json").write_text(json.dumps(result, indent=2))
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["run", "status"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--agents", type=int, default=100)
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--clients", type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--segment-days", type=int, default=1, help="days played by one call")
    parser.add_argument("--daily-follow", type=float, default=0.0)
    parser.add_argument(
        "--follow-back",
        action="store_true",
        help="secondary follow and follow back at 1.0 (not the baseline)",
    )
    parser.add_argument(
        "--llm-model", help="language-model agents of this model (omit: rule-based agents)"
    )
    parser.add_argument(
        "--annotations",
        action="store_true",
        help="server: sentiment and emotion annotation on (F7)",
    )
    parser.add_argument(
        "--toxicity", action="store_true", help="with --annotations: toxicity too (needs detoxify)"
    )
    parser.add_argument(
        "--stress-reward",
        action="store_true",
        help="stress/reward on the server and the agents, with the churn of the stress model (F8; language-model agents)",
    )
    parser.add_argument(
        "--opinions",
        action="store_true",
        help="opinion dynamics (bounded confidence) on the agents (F8; language-model agents)",
    )
    parser.add_argument(
        "--client-emotions",
        action="store_true",
        help="LLM agents annotate the emotions of their texts (a second model call per text)",
    )
    parser.add_argument("--llm-backend", choices=["compat", "stub"], default="compat")
    parser.add_argument(
        "--translate-reference",
        help="a run folder of tools/run_baseline.py: the client configuration is the reference's, translated (equivalence campaign)",
    )
    parser.add_argument(
        "--llm-url", help="OpenAI-compatible endpoint of the model (backend compat)"
    )
    parser.add_argument("--timeout", type=float, default=160.0, help="seconds a segment may take")
    args = parser.parse_args(argv)
    out = Path(args.out)
    state_file = out / "f5_state.json"
    if args.action == "status":
        print(state_file.read_text() if state_file.exists() else "not started")
        return 0
    state = json.loads(state_file.read_text()) if state_file.exists() else prepare(out, args)
    if state["days_done"] >= state["days"]:
        print(json.dumps({"done": True, "result": str(out / "result.json")}))
        return 0
    if state.get(
        "in_progress"
    ):  # the previous call was killed in the middle of a segment: back to its start
        restore(out)
        print("an interrupted segment was undone", file=sys.stderr)
    snapshot(out)
    state["in_progress"] = True
    state_file.write_text(json.dumps(state, indent=2))
    days = min(args.segment_days, state["days"] - state["days_done"])
    segment = run_segment(out, state, days, args.timeout)
    state["in_progress"] = False
    state["segments"].append(segment)
    state["days_done"] += days
    state_file.write_text(json.dumps(state, indent=2))
    done = state["days_done"] >= state["days"]
    if done:
        finish(out, state)
    print(
        json.dumps(
            {"segment": segment, "days_done": state["days_done"], "of": state["days"], "done": done}
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
