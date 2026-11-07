#!/usr/bin/env python3
"""Baseline scenario runner for the REFERENCE forum simulator (YServerReddit + YClientReddit).

Runs the reference server as a real process and the reference client (library entry point, one client) against it,
with a generated config and a fixed seed, then extracts metrics from the server database. The reference trees are
never written to: all state (databases, logs, client content store) lives under --out.

Scenarios
    rule_based   agents of the reference's rule-based path (FakeAgent, config ``llm_agents: [null]``); no LLM calls
    stub_model   LLM-driven agents (Agent); every LLM call is answered by tools/stub_llm_server.py (deterministic)

Usage
    python tools/run_baseline.py --reference-server REF/YServerReddit --reference-client REF/YClientReddit \\
        --scenario rule_based --seed 1 --agents 100 --days 3 --out runs
    python tools/run_baseline.py --reference-server ... --reference-client ... --all --out runs \\
        --metrics-json tests/parity/baseline-metrics.json

Seeds: the client process is started with PYTHONHASHSEED=<seed> and, before anything of the reference is imported,
``random.seed``, ``numpy.random.seed`` and ``Faker.seed`` are set to <seed> (the reference sets no seed itself; Faker owns
its own random stream, hence the third call). The server is NOT free of randomness: four routes (/read, /search,
/read_mentions, follow suggestions) use ``ORDER BY random()``, SQLite's unseedable PRNG. The server process therefore
registers a seeded replacement for SQLite's ``random()`` (same range, same uniform semantics, seed = run seed) on every
connection, via a SQLAlchemy "connect" listener in this script; the reference is not edited. ``--no-server-seed`` runs
the server as is.

Internal modes (spawned by this script): --_server CONFIG, --_client CONFIG.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENARIOS = ("rule_based", "stub_model")
SEEDS = (1, 2, 3)
SLOTS = 24
LLM_MODEL_NAME = "stubllm"  # no ':' and not port 11434 -> the client takes its langchain-openai path, not ollama


# ----------------------------------------------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8")


def wait_http(url, timeout=60, proc=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"process exited early (code {proc.returncode}) while waiting for {url}")
        try:
            return http_get(url, timeout=2)
        except Exception:
            time.sleep(0.2)
    raise TimeoutError(f"{url} not reachable after {timeout}s")


def ensure_vader_nltk_data(root: Path) -> Path:
    """The reference server uses nltk's VADER, whose lexicon nltk downloads at start-up (no network here).
    vaderSentiment ships the very same lexicon file; repackage it where nltk looks for it (NLTK_DATA)."""
    target = root / "sentiment" / "vader_lexicon.zip"
    if not target.exists():
        import vaderSentiment
        lex = Path(vaderSentiment.__file__).parent / "vader_lexicon.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w") as z:
            z.write(lex, "vader_lexicon/vader_lexicon.txt")
    return root


REACTION_BUG_OLD = "post_sentiment = db.session.scalars(select(Post_Sentiment).filter_by(post_id=int(post_id))).all()"
REACTION_BUG_NEW = ("post_sentiment = db.session.scalars(select(Post_Sentiment).filter_by(post_id=int(post_id), "
                    "is_reaction=0)).all()")


def prepare_server_copy(ref_server: Path, work: Path, patch: bool) -> Path:
    """Private copy of the reference server (the reference tree itself stays untouched). With ``patch`` the one-line
    fix for the reference's exponential post_sentiment growth is applied to the copy (see tests/parity/baseline-scenarios.md):
    POST /reaction reads ALL post_sentiment rows of the post, including the rows earlier reactions added, and writes one new
    row per row read, so a post's rows double with every reaction (13 reactions = 8192 rows, one request = 93 s).
    The fix reads only the text rows (is_reaction=0), which is what the code comment ("get compound sentiment of post") means."""
    dst = work / "YServerReddit"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ref_server, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "instance", "meta",
                                                                   "experiments", ".git"))
    if patch:
        f = dst / "y_server" / "routes" / "content_management.py"
        src = f.read_text(encoding="utf-8")
        if src.count(REACTION_BUG_OLD) != 1:
            raise RuntimeError("reference changed: reaction sentiment line not found exactly once; update the patch "
                               "or run with --unpatched")
        f.write_text(src.replace(REACTION_BUG_OLD, REACTION_BUG_NEW), encoding="utf-8")
    return dst


# ----------------------------------------------------------------------------------------------------------------------
# configs
# ----------------------------------------------------------------------------------------------------------------------
def build_configs(a, run_dir: Path, server_port: int, llm_port: int):
    ref_server, ref_client = Path(a.reference_server), Path(a.reference_client)
    name = f"baseline_{a.scenario}_s{a.seed}"
    db_path = run_dir / "server.db"
    shutil.copyfile(ref_server / "data_schema" / "database_clean_server.db", db_path)

    scfg = json.loads((ref_server / "config_files" / "exp_config.json").read_text(encoding="utf-8"))
    scfg.update({
        "name": name, "host": "127.0.0.1", "port": server_port, "debug": "False", "reset_db": "True",
        "database_uri": f"sqlite:///{db_path}", "data_path": str(run_dir),
        # annotation: heavy models OFF; VADER sentiment stays on (offline lexicon, see ensure_vader_nltk_data)
        "toxicity_annotation": False, "perspective_api": None, "emotion_annotation": False,
        "sentiment_annotation": True,
    })

    ccfg = json.loads((ref_client / "config_files" / "config.json").read_text(encoding="utf-8"))
    sim, ag = ccfg["simulation"], ccfg["agents"]
    ccfg["servers"].update({"api": f"http://127.0.0.1:{server_port}/",
                            "llm": f"http://127.0.0.1:{llm_port}/v1", "llm_v": f"http://127.0.0.1:{llm_port}/v1",
                            "llm_api_key": "NULL", "llm_v_api_key": "NULL"})
    sim.update({"name": name, "client": "YClientBase", "days": a.days, "slots": SLOTS, "starting_agents": a.agents,
                "emotion_annotation": False})
    # No news feeds / images offline: those actions could only be no-ops, so they are switched off (all other
    # action weights and every other simulation/agent/post parameter are the reference config.json values).
    sim["actions_likelihood"].update({"image": 0.0, "share_link": 0.0})
    if a.scenario == "rule_based":
        ag["llm_agents"] = [None]
    else:
        ag["llm_agents"] = [LLM_MODEL_NAME]
    ag["llm_v_agent"] = [LLM_MODEL_NAME]
    if getattr(a, "llm_url", None):  # pilot with a real model: same endpoint and model as the YForum side
        ccfg["servers"].update({"llm": a.llm_url, "llm_v": a.llm_url})
        if a.scenario != "rule_based":
            ag["llm_agents"] = [a.llm_model or LLM_MODEL_NAME]
    # The client draws a uuid4 "memory run id" per process (stored in memory_* tables and mixed into comment
    # client_action_id hashes) unless the config provides one: pin it so that databases can be compared byte for byte.
    ag["memory_run_id"] = name
    return scfg, ccfg, name


# ----------------------------------------------------------------------------------------------------------------------
# internal modes
# ----------------------------------------------------------------------------------------------------------------------
def serve_main(a):
    """Reference server, same wiring as y_server_run.start_server minus nltk.download (needs network)."""
    cfgp = Path(a._server).resolve()
    ref = Path(a.reference_server).resolve()
    os.environ["YSERVER_CONFIG"] = str(cfgp)
    sys.dont_write_bytecode = True
    os.chdir(cfgp.parent)
    sys.path.insert(0, str(ref))
    config = json.loads(cfgp.read_text())
    from y_server import app  # noqa: E402
    if a.server_seed is not None:
        import random as _random
        import sqlite3
        from sqlalchemy import event
        from sqlalchemy.engine import Engine
        rng = _random.Random(int(a.server_seed))

        @event.listens_for(Engine, "connect")
        def _seeded_sqlite_random(dbapi_con, _rec):
            if isinstance(dbapi_con, sqlite3.Connection):
                dbapi_con.create_function("random", 0, lambda: rng.randint(-2 ** 63, 2 ** 63 - 1))
    app.config["perspective_api"] = config.get("perspective_api")
    app.config["toxicity_annotation"] = config.get("toxicity_annotation", False)
    app.config["sentiment_annotation"] = config.get("sentiment_annotation", False)
    app.config["share_enabled"] = bool((config.get("share") or {}).get("enabled", False))
    app.config["emotion_annotation"] = config.get("emotion_annotation", False)
    app.config["sync_timeout_seconds"] = config.get("sync_timeout_seconds", 300)
    from y_server.federation import init_federation
    init_federation(config)
    app.run(debug=False, port=int(config["port"]), host=config["host"], threaded=True)


def client_main(a):
    """Reference client, library entry point (same wiring as scripts/run_forum_simulation.py / y_client.py)."""
    import random
    import numpy as np
    from faker import Faker
    seed = int(a.seed)
    random.seed(seed)
    np.random.seed(seed)
    Faker.seed(seed)
    sys.dont_write_bytecode = True
    cfgp = Path(a._client).resolve()
    ref = Path(a.reference_client).resolve()
    os.chdir(cfgp.parent)  # the client reads ./config_files/nationality_locale.json and writes ./experiments/
    sys.path.insert(0, str(ref))
    prompts = ref / "config_files" / "prompts.json"
    from y_client.recsys import CONTENT_RECSYS  # noqa: F401  (import order as in y_client.py)
    from y_client import prompt_store
    prompt_store.use_language_from_folder(str(prompts.parent))
    import y_client.recsys
    from y_client.clients.client_base import YClientBase
    content_recsys = y_client.recsys.ReverseChronoFollowersPopularity()
    follow_recsys = y_client.recsys.PreferentialAttachment(leaning_bias=1.5)
    exp = YClientBase(str(cfgp), str(prompts), agents_filename=None, owner="admin",
                      agents_output=str(cfgp.parent / "agents.json"), graph_file=None)
    exp.set_recsys(content_recsys, follow_recsys)
    exp.create_initial_population()
    exp.save_agents()
    exp.run_simulation()
    print("CLIENT_DONE", flush=True)


# ----------------------------------------------------------------------------------------------------------------------
# metrics
# ----------------------------------------------------------------------------------------------------------------------
def gini(xs):
    xs = sorted(float(x) for x in xs)
    n, s = len(xs), sum(xs)
    if n == 0 or s == 0:
        return 0.0
    return (2 * sum((i + 1) * x for i, x in enumerate(xs)) / (n * s)) - (n + 1) / n


def dist(xs):
    xs = [float(x) for x in xs]
    if not xs:
        return {"n": 0, "mean": None, "std": None, "gini": None, "max": None, "median": None, "p90": None,
                "share_zero": None}
    s = sorted(xs)
    return {"n": len(xs), "mean": statistics.fmean(xs), "std": statistics.pstdev(xs), "gini": gini(xs),
            "max": s[-1], "median": statistics.median(xs), "p90": s[min(len(s) - 1, int(math.ceil(0.9 * len(s))) - 1)],
            "share_zero": sum(1 for x in xs if x == 0) / len(xs)}


def db_fingerprint(con):
    """sha256 over the whole server database content, rows ordered by primary key. Left out: the sim-clock table
    ``simulation_client`` (client pid, wall-clock floats) and every column declared DATETIME/TIMESTAMP (wall-clock times
    written by the memory subsystem); all of it is content-free bookkeeping. Returns (overall, row counts, per-table hashes,
    masked columns)."""
    h = hashlib.sha256()
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]
    counts, hashes, masked = {}, {}, []
    for t in tables:
        if t == "simulation_client":
            continue
        cols = con.execute(f'pragma table_info("{t}")').fetchall()
        skip = {i for i, c in enumerate(cols) if any(k in (c[2] or "").upper() for k in ("DATE", "TIME"))}
        masked += [f"{t}.{cols[i][1]}" for i in sorted(skip)]
        th = hashlib.sha256()
        rows = con.execute(f'select * from "{t}" order by 1').fetchall()
        counts[t] = len(rows)
        for r in rows:
            th.update(repr(tuple(None if i in skip else v for i, v in enumerate(r))).encode())
        hashes[t] = th.hexdigest()[:16]
        h.update(t.encode())
        h.update(th.digest())
    return h.hexdigest(), counts, hashes, masked


def compute_metrics(db_path: Path, n_days: int, n_initial: int):
    con = sqlite3.connect(str(db_path))
    q = lambda sql, *p: con.execute(sql, p).fetchall()
    one = lambda sql, *p: con.execute(sql, p).fetchone()[0]
    m = {}

    users = [r[0] for r in q("select id from user_mgmt where username != 'admin' order by id")]
    admin_like = one("select count(*) from user_mgmt") - len(users)
    m["users_registered"] = len(users)
    m["users_initial"] = n_initial
    m["users_left"] = one("select count(*) from user_mgmt where left_on is not null and username != 'admin'")
    uset = set(users)

    # --- content -----------------------------------------------------------------------------------------------------
    m["posts"] = one("select count(*) from post where comment_to = -1")
    m["posts_shares"] = one("select count(*) from post where comment_to = -1 and shared_from != -1")
    m["comments"] = one("select count(*) from post where comment_to != -1")
    m["moderation_comments"] = one("select count(*) from post where is_moderation_comment = 1")
    m["posts_with_topic"] = one("select count(distinct post_id) from post_topics")
    m["reactions_total"] = one("select count(*) from reactions")
    m["reactions_by_type"] = {t: c for t, c in q("select type, count(*) from reactions group by type order by type")}
    m["follows"] = one("select count(*) from follow where action = 'follow'")
    m["unfollows"] = one("select count(*) from follow where action = 'unfollow'")
    m["hashtags_distinct"] = one("select count(*) from hashtags")
    m["hashtag_uses"] = one("select count(*) from post_hashtags")
    m["mentions"] = one("select count(*) from mentions")
    m["reports"] = one("select count(*) from reported")
    m["reports_by_type"] = {t: c for t, c in q("select type, count(*) from reported group by type order by type")}

    # --- threads -------------------------------------------------------------------------------------------------------
    parent = {pid: cto for pid, cto in q("select id, comment_to from post")}
    depth_cache = {}

    def depth(pid):
        chain, cur = [], pid
        while cur not in depth_cache:
            p = parent.get(cur)
            if p is None:           # dangling parent
                depth_cache[cur] = 1
                break
            if p == -1:
                depth_cache[cur] = 0
                break
            chain.append(cur)
            cur = p
            if len(chain) > 10000:  # cycle guard
                depth_cache[cur] = 0
                break
        base = depth_cache[cur]
        for c in reversed(chain):
            base += 1
            depth_cache[c] = base
        return depth_cache[pid]

    def root_of(pid):
        cur, steps = pid, 0
        while parent.get(cur, -1) not in (-1, None) and steps < 10000:
            cur = parent[cur]
            steps += 1
        return cur

    thread_max, thread_size = {}, {}
    comment_depths = []
    for pid, cto in parent.items():
        d = depth(pid)
        r = root_of(pid)
        thread_max[r] = max(thread_max.get(r, 0), d)
        thread_size[r] = thread_size.get(r, 0) + 1
        if cto != -1:
            comment_depths.append(d)
    tmax = list(thread_max.values())
    m["threads"] = len(tmax)
    m["thread_depth_avg"] = statistics.fmean(tmax) if tmax else 0.0
    m["thread_depth_max"] = max(tmax) if tmax else 0
    commented = [x for x in tmax if x > 0]
    m["threads_with_comments"] = len(commented)
    m["thread_depth_avg_commented"] = statistics.fmean(commented) if commented else 0.0
    m["comment_depth_avg"] = statistics.fmean(comment_depths) if comment_depths else 0.0
    m["thread_size_avg"] = statistics.fmean(thread_size.values()) if thread_size else 0.0
    m["thread_size_max"] = max(thread_size.values()) if thread_size else 0

    # --- per-user distributions ----------------------------------------------------------------------------------------
    roots_by_user = {u: 0 for u in users}
    comments_by_user = {u: 0 for u in users}
    for uid, cto in q("select user_id, comment_to from post"):
        if uid in uset:
            (roots_by_user if cto == -1 else comments_by_user)[uid] += 1
    m["posts_per_user"] = dist(roots_by_user.values())
    m["comments_per_user"] = dist(comments_by_user.values())
    m["items_per_user"] = dist([roots_by_user[u] + comments_by_user[u] for u in users])

    # --- activity by day / slot ----------------------------------------------------------------------------------------
    rounds = {rid: (day, hour) for rid, day, hour in q("select id, day, hour from rounds")}
    m["rounds_in_db"] = len(rounds)
    days = list(range(n_days))
    pd_ = {k: [0] * n_days for k in ("posts", "comments", "reactions", "follows", "unfollows", "total")}
    ps_ = {k: [0] * SLOTS for k in ("posts", "comments", "reactions", "follows", "unfollows", "total")}

    def bump(kind, rid):
        dh = rounds.get(rid)
        if dh is None or not (0 <= dh[0] < n_days):
            return
        pd_[kind][dh[0]] += 1
        ps_[kind][dh[1]] += 1
        pd_["total"][dh[0]] += 1
        ps_["total"][dh[1]] += 1

    for rid, cto in q("select round, comment_to from post"):
        bump("posts" if cto == -1 else "comments", rid)
    for (rid,) in q("select round from reactions"):
        bump("reactions", rid)
    for rid, act in q("select round, action from follow"):
        bump("follows" if act == "follow" else "unfollows", rid)
    m["per_day"] = pd_
    m["per_slot"] = ps_
    m["activity_in_window_total"] = sum(pd_["total"])

    # --- who was active -------------------------------------------------------------------------------------------------
    authored = {u for u in roots_by_user if roots_by_user[u] or comments_by_user[u]}
    reacted = {r[0] for r in q("select distinct user_id from reactions")} & uset
    followed_actor = {r[0] for r in q("select distinct user_id from follow")} & uset
    active_any = authored | reacted | followed_actor
    m["agents_authored"] = len(authored)
    m["agents_active_any"] = len(active_any)
    m["share_agents_authored"] = len(authored) / len(users) if users else 0.0
    m["share_agents_active_any"] = len(active_any) / len(users) if users else 0.0
    initial = set(users[:n_initial])
    m["share_initial_agents_active_any"] = len(active_any & initial) / max(1, len(initial))

    # --- follower graph (Follow.user_id = actor, Follow.follower_id = followee: reference naming is inverted) ---------
    state = {}
    for actor, target, act in q("select user_id, follower_id, action from follow order by round, id"):
        state[(actor, target)] = act
    indeg = {u: 0 for u in users}
    for (actor, target), act in state.items():
        if act == "follow" and target in indeg:
            indeg[target] += 1
    m["follow_edges_final"] = sum(indeg.values())
    m["follower_in_degree"] = dist(indeg.values())

    # --- sentiment (VADER, server side; recorded per post/comment topic) ---------------------------------------------------
    srow = one("select count(*) from post_sentiment")
    m["sentiment_rows"] = srow
    for key, where in (("sentiment_compound_mean_text", "is_reaction = 0"), ("sentiment_compound_mean_all", "1=1")):
        v = one(f"select avg(compound) from post_sentiment where {where}")
        m[key] = v
    m["sentiment_pos_mean_text"] = one("select avg(pos) from post_sentiment where is_reaction = 0")
    m["sentiment_neg_mean_text"] = one("select avg(neg) from post_sentiment where is_reaction = 0")

    # --- content diversity (cheap proxy for repetitiveness) --------------------------------------------------------------
    texts = [r[0] for r in q("select tweet from post")]
    m["distinct_texts"] = len(set(texts))
    m["distinct_text_share"] = len(set(texts)) / len(texts) if texts else None

    fp, per_table, hashes, masked = db_fingerprint(con)
    m["db_fingerprint_masked_columns"] = masked
    m["db_fingerprint"] = fp
    m["db_row_counts"] = per_table
    m["db_table_hashes"] = hashes
    con.close()
    return m


def flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
            for i, x in enumerate(v):
                out[f"{key}[{i}]"] = x
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = v
    return out


def summarize(per_seed: dict):
    """mean / sample std (ddof=1) across seeds, for every numeric leaf (lists elementwise)."""
    flats = [flatten({k: v for k, v in r.items() if k not in ("db_fingerprint", "db_row_counts", "db_table_hashes",
                                                                       "db_fingerprint_masked_columns")}) for r in per_seed.values()]
    keys = sorted(set().union(*[f.keys() for f in flats])) if flats else []
    out = {"n_seeds": len(flats), "std_kind": "sample (ddof=1)", "mean": {}, "std": {}}
    for k in keys:
        vals = [f[k] for f in flats if f.get(k) is not None]
        if not vals:
            continue
        out["mean"][k] = statistics.fmean(vals)
        out["std"][k] = statistics.stdev(vals) if len(vals) > 1 else 0.0
    return out


# ----------------------------------------------------------------------------------------------------------------------
# one run
# ----------------------------------------------------------------------------------------------------------------------
def count_requests(log_path: Path):
    n, by_path = 0, {}
    if not log_path.exists():
        return None, {}
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"request_complete"' not in line:
                continue
            n += 1
            try:
                p = json.loads(line).get("path", "?")
            except ValueError:
                continue
            by_path[p] = by_path.get(p, 0) + 1
    return n, dict(sorted(by_path.items(), key=lambda kv: -kv[1]))


def run_one(a, scenario, seed, tag=""):
    a = argparse.Namespace(**{**vars(a), "scenario": scenario, "seed": seed})
    run_dir = (Path(a.out) / scenario / f"seed{seed}{tag}").resolve()
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    (run_dir / "client").mkdir()
    (run_dir / "client" / "experiments").mkdir()
    (run_dir / "client" / "config_files").mkdir()
    ref_client = Path(a.reference_client).resolve()
    shutil.copyfile(ref_client / "config_files" / "nationality_locale.json",
                    run_dir / "client" / "config_files" / "nationality_locale.json")

    nltk_root = ensure_vader_nltk_data(Path(a.out).resolve() / "_nltk_data")
    server_port = free_port()
    stub_port_file = run_dir / "stub.port"
    stub_log = run_dir / "stub_calls.jsonl"
    me = str(Path(__file__).resolve())
    procs = []
    try:
        stub = subprocess.Popen([sys.executable, str(HERE / "stub_llm_server.py"), "--port", "0",
                                 "--port-file", str(stub_port_file), "--calls-log", str(stub_log)]
                                + (["--dump-prompts", str(run_dir / "stub_prompts.jsonl")] if a.dump_prompts else []),
                                stdout=open(run_dir / "stub.out", "w"), stderr=subprocess.STDOUT)
        procs.append(stub)
        for _ in range(100):
            if stub_port_file.exists() and stub_port_file.read_text().strip():
                break
            time.sleep(0.1)
        llm_port = int(stub_port_file.read_text().strip())
        wait_http(f"http://127.0.0.1:{llm_port}/health", 20, stub)

        scfg, ccfg, name = build_configs(a, run_dir, server_port, llm_port)
        scfg_path, ccfg_path = run_dir / "server_config.json", run_dir / "client" / "config.json"
        scfg_path.write_text(json.dumps(scfg, indent=2))
        ccfg_path.write_text(json.dumps(ccfg, indent=2))

        env = {**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONDONTWRITEBYTECODE": "1",
               "NLTK_DATA": str(nltk_root), "PYTHONUNBUFFERED": "1"}
        for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
            env.pop(k, None)  # everything is on 127.0.0.1
        env["NO_PROXY"] = "127.0.0.1,localhost"
        common = ["--reference-server", str(a.reference_server), "--reference-client", str(a.reference_client)]
        server_common = ["--reference-server", str(a.server_src), "--reference-client", str(a.reference_client)]
        if not a.no_server_seed:
            server_common += ["--server-seed", str(seed)]
        server = subprocess.Popen([sys.executable, me, "--_server", str(scfg_path), *server_common],
                                  stdout=open(run_dir / "server.out", "w"), stderr=subprocess.STDOUT, env=env)
        procs.append(server)
        wait_http(f"http://127.0.0.1:{server_port}/current_time", 90, server)

        t0 = time.time()
        client = subprocess.Popen([sys.executable, me, "--_client", str(ccfg_path), "--seed", str(seed), *common],
                                  stdout=open(run_dir / "client.out", "w"), stderr=subprocess.STDOUT, env=env,
                                  cwd=str(run_dir / "client"))
        try:
            rc = client.wait(timeout=a.timeout)
        except subprocess.TimeoutExpired:
            client.kill()
            raise RuntimeError(f"client exceeded --timeout {a.timeout}s")
        wall = time.time() - t0
        if rc != 0:
            raise RuntimeError(f"client exited with {rc}; see {run_dir / 'client.out'}")
        try:
            # the stub counts its own calls only: with --llm-url the model is elsewhere and nothing counts them
            stub_stats = None if getattr(a, "llm_url", None) else json.loads(http_get(f"http://127.0.0.1:{llm_port}/stats"))
        except Exception:
            stub_stats = None
    finally:
        for p in reversed(procs):
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()

    m = compute_metrics(run_dir / "server.db", a.days, a.agents)
    n_req, by_path = count_requests(run_dir / "_server.log")
    rounds_done = a.days * SLOTS
    m.update({"server_patched": bool(a.patched), "server_seeded": not a.no_server_seed, "wall_seconds": round(wall, 2), "rounds_simulated": rounds_done,
              "rounds_per_second": round(rounds_done / wall, 3),
              "requests_count": n_req, "requests_per_second": round(n_req / wall, 1) if n_req else None,
              "requests_by_path_top": dict(list(by_path.items())[:12]),
              "llm_calls": stub_stats["calls"] if stub_stats else None,
              "llm_calls_by_kind": stub_stats["by_kind"] if stub_stats else None})
    (run_dir / "metrics.json").write_text(json.dumps(m, indent=1, sort_keys=True))
    print(f"[{scenario} seed={seed}{tag}] wall={wall:.1f}s posts={m['posts']} comments={m['comments']} "
          f"reactions={m['reactions_total']} follows={m['follows']} requests={n_req} "
          f"llm_calls={m['llm_calls'] if m['llm_calls'] is not None else 'not counted (real endpoint)'} "
          f"fp={m['db_fingerprint'][:12]}", flush=True)
    return m


def versions():
    import platform
    from importlib import metadata
    out = {"python": platform.python_version()}
    for dist in ("numpy", "Faker", "Flask", "SQLAlchemy", "Flask-SQLAlchemy", "langchain-openai", "openai", "networkx",
                 "nltk", "vaderSentiment", "requests"):
        try:
            out[dist] = metadata.version(dist)
        except Exception:
            out[dist] = None
    return out


def repro_report(a):
    """Compare every seed with its repeat (same seed, same single client), per scenario; and check that different seeds
    give different databases."""
    rep = {}
    for sc in SCENARIOS:
        base = Path(a.out) / sc
        fps, pairs = {}, {}
        for s in SEEDS:
            p1, p2 = base / f"seed{s}" / "metrics.json", base / f"seed{s}_repeat" / "metrics.json"
            if p1.exists():
                fps[str(s)] = json.loads(p1.read_text())["db_fingerprint"]
            if p1.exists() and p2.exists():
                m1, m2 = json.loads(p1.read_text()), json.loads(p2.read_text())
                pairs[str(s)] = {
                    "fingerprint_run1": m1["db_fingerprint"], "fingerprint_run2": m2["db_fingerprint"],
                    "identical": m1["db_fingerprint"] == m2["db_fingerprint"],
                    "tables_differing": [t for t in m1["db_table_hashes"]
                                         if m1["db_table_hashes"][t] != m2["db_table_hashes"].get(t)],
                    "wall_seconds": [m1["wall_seconds"], m2["wall_seconds"]],
                    "requests_count": [m1["requests_count"], m2["requests_count"]]}
        if pairs:
            rep[sc] = {"repeat_pairs": pairs, "all_repeats_identical": all(v["identical"] for v in pairs.values()),
                       "fingerprints_by_seed": fps,
                       "different_seeds_give_different_dbs": len(set(fps.values())) == len(fps)}
    return rep


def aggregate(a):
    out = {"_meta": {
        "agents": a.agents, "days": a.days, "slots_per_day": SLOTS, "seeds": list(SEEDS),
        "client": "YClientBase (library entry point), single client process",
        "content_recsys": "ReverseChronoFollowersPopularity", "follow_recsys": "PreferentialAttachment(leaning_bias=1.5)",
        "sentiment": "VADER (nltk SentimentIntensityAnalyzer, lexicon from vaderSentiment), server side",
        "server_random": ("SQLite random() replaced by a PRNG seeded with the run seed (wrapper, reference not edited)"
                          if not a.no_server_seed else "none: SQLite random() unseeded"),
        "versions": versions(),
        "reference_server_patch": ("reaction-sentiment fix (post_sentiment read filtered to is_reaction=0), applied to a private copy"
                                   if a.patched else "none (unpatched reference)"),
        "std": "sample std across seeds (ddof=1); per-user 'std' inside distributions is population std",
    }}
    for sc in SCENARIOS:
        per = {}
        for s in SEEDS:
            p = Path(a.out) / sc / f"seed{s}" / "metrics.json"
            if p.exists():
                per[str(s)] = json.loads(p.read_text())
        if per:
            out[sc] = {**per, "summary": summarize(per)}
    rr = repro_report(a)
    if rr:
        out["_reproducibility"] = rr
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reference-server", required=True, help="path to YServerReddit (read-only)")
    ap.add_argument("--reference-client", required=True, help="path to YClientReddit (read-only)")
    ap.add_argument("--scenario", choices=SCENARIOS)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--agents", type=int, default=100)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--out", default="baseline_runs", help="directory for run artefacts (databases, logs, metrics)")
    ap.add_argument("--all", action="store_true", help="both scenarios x seeds 1,2,3, sequentially")
    ap.add_argument("--metrics-json", help="with --all (or --aggregate-only): write the aggregated metrics here")
    ap.add_argument("--aggregate-only", action="store_true", help="only aggregate existing <out>/*/seed*/metrics.json")
    ap.add_argument("--llm-url", help="pilot: OpenAI-compatible endpoint used instead of the stub (e.g. http://127.0.0.1:11434/v1)")
    ap.add_argument("--llm-model", help="pilot: model name of the agents when --llm-url is given")
    ap.add_argument("--no-repro", action="store_true", help="with --all: skip the repeat of every seed (exact-reproducibility check)")
    ap.add_argument("--timeout", type=int, default=3000, help="client wall-clock limit per run (seconds)")
    ap.add_argument("--dump-prompts", action="store_true", help="debug: stub records every prompt/reply")
    ap.add_argument("--no-server-seed", action="store_true",
                    help="do not replace SQLite random() by a seeded PRNG in the server (the reference's own, "
                         "non-reproducible behaviour)")
    ap.add_argument("--server-seed", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--unpatched", action="store_true",
                    help="run the reference server exactly as is (no reaction-sentiment fix); with >~15 reactions on one post "
                         "a single /reaction request can take minutes, see tests/parity/baseline-scenarios.md")
    ap.add_argument("--_server"), ap.add_argument("--_client")
    a = ap.parse_args()
    a.reference_server = str(Path(a.reference_server).resolve())
    a.reference_client = str(Path(a.reference_client).resolve())

    if a._server:
        return serve_main(a)
    if a._client:
        return client_main(a)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    a.patched = not a.unpatched
    if not a.aggregate_only:
        a.server_src = str(prepare_server_copy(Path(a.reference_server), Path(a.out).resolve() / "_server_copy", a.patched))
    if a.aggregate_only:
        pass
    elif a.all:
        for sc in SCENARIOS:
            for s in SEEDS:
                run_one(a, sc, s)
        if not a.no_repro:
            for sc in SCENARIOS:
                for s in SEEDS:
                    run_one(a, sc, s, tag="_repeat")
    else:
        if not a.scenario:
            ap.error("--scenario is required unless --all / --aggregate-only")
        run_one(a, a.scenario, a.seed)
    if a.metrics_json and (a.all or a.aggregate_only):
        Path(a.metrics_json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.metrics_json).write_text(json.dumps(aggregate(a), indent=1, sort_keys=True) + "\n")
        print(f"wrote {a.metrics_json}")


if __name__ == "__main__":
    main()
