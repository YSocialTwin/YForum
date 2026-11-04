#!/usr/bin/env python3
"""Record golden request/response pairs and DB snapshots from the reference server (F0).

Usage:
    python tools/record_golden.py --reference ../YServerReddit --out tests/golden [--check]
    python tools/record_golden.py --reference ../YServerReddit --out /tmp/x --groups s00_seed,s20_content

The reference server (YServerReddit, read-only) is driven in-process through the Flask
test client on a private throw-away database copied from the reference's clean schema.
Steps live in tools/golden_steps/s<NN>_<name>.py; each defines ``STEPS`` (a list of dicts,
see tools/golden_steps/README.md). Each group runs in its OWN fresh database (one subprocess per
group) after s00_seed, so a group may rely only on the seed state, never on other groups.

Determinism: ids are the reference's autoincrement ids from a fresh database; time-dependent
values (see TS_KEYS and DateTime columns) are replaced with "<TS>". ``--check`` records twice
and fails if the two outputs differ.
"""
import argparse
import atexit
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

TS_KEYS = {"timestamp", "last_seen", "last_heartbeat", "created_at", "updated_at", "ts", "last_seen_at",
           "registered_at", "heartbeat_at"}


REF_ROOT = ""


def _clean_str(v: str) -> str:
    """No machine-specific absolute path may reach the golden files."""
    import re
    if REF_ROOT:
        v = v.replace(REF_ROOT, "<REF>")
    return re.sub(r"/(?:tmp|var/folders|private/tmp)/[^\s\"'\\]*", "<TMP>", v)


def norm(obj):
    if isinstance(obj, str):
        return _clean_str(obj)
    if isinstance(obj, dict):
        return {k: ("<TS>" if k in TS_KEYS and v is not None else norm(v)) for k, v in sorted(obj.items())}
    if isinstance(obj, list):
        return [norm(v) for v in obj]
    return obj


def bootstrap(reference: Path):
    global REF_ROOT
    REF_ROOT = str(reference)
    tmp = Path(tempfile.mkdtemp(prefix="yforum_golden_"))
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    cfg = json.loads((reference / "config_files" / "exp_config.json").read_text(encoding="utf-8"))
    db = tmp / "golden_server.db"
    shutil.copyfile(reference / "data_schema" / "database_clean_server.db", db)
    cfg.update({"name": "golden", "reset_db": "True", "database_uri": f"sqlite:///{db}"})
    cfgp = tmp / "exp_config.json"
    cfgp.write_text(json.dumps(cfg), encoding="utf-8")
    os.environ["YSERVER_CONFIG"] = str(cfgp)
    os.chdir(reference)
    sys.path.insert(0, str(reference))
    return cfg


def load_groups(steps_dir: Path, wanted):
    files = sorted(p for p in steps_dir.glob("s[0-9][0-9]_*.py"))
    out = []
    for p in files:
        if wanted and p.stem not in wanted:
            continue
        spec = importlib.util.spec_from_file_location(p.stem, p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out.append((p.stem, mod.STEPS))
    return out


def parse_body(resp):
    raw = resp.get_data(as_text=True)
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def run_steps(client, groups):
    records = []
    for group, steps in groups:
        for i, st in enumerate(steps):
            method = st.get("method", "POST").upper()
            kwargs = {}
            if st.get("query"):
                kwargs["query_string"] = st["query"]
            if "json" in st:
                kwargs["data"] = json.dumps(st["json"])
                kwargs["content_type"] = "application/json"
            resp = client.open(st["path"], method=method, **kwargs)
            records.append(norm({
                "group": group, "index": i, "name": st["name"], "kind": st.get("kind", "normal"),
                "method": method, "path": st["path"], "query": st.get("query"), "json": st.get("json"),
                "status": resp.status_code, "response": parse_body(resp),
            }))
    return records


def snapshot(db, app):
    from sqlalchemy import DateTime
    snap = {}
    with app.app_context():
        for table in sorted(db.metadata.sorted_tables, key=lambda t: t.name):
            cols = [c for c in table.columns]
            rows = []
            try:
                for row in db.session.execute(table.select()).fetchall():
                    d = {}
                    for c, v in zip(cols, row):
                        d[c.name] = "<TS>" if isinstance(c.type, DateTime) and v is not None else v
                    rows.append(d)
            except Exception:
                continue  # table not created in this database
            rows.sort(key=lambda r: json.dumps(r, sort_keys=True, default=str))
            if rows:
                snap[table.name] = rows
    return snap


def record(reference: Path, steps_dir: Path, wanted):
    bootstrap(reference)
    from y_server import app, db  # noqa: E402  (after bootstrap)
    groups = load_groups(steps_dir, wanted)
    client = app.test_client()
    records = run_steps(client, groups)
    return records, snapshot(db, app)


def run_all(reference: Path, steps_dir: Path, out: Path):
    """One fresh database and one subprocess per group: s00_seed + group (groups never share state)."""
    import subprocess
    groups = [p.stem for p in sorted(steps_dir.glob("s[0-9][0-9]_*.py")) if p.stem != "s00_seed"]
    for g in groups:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--reference", str(reference),
               "--out", str(out / g), "--groups", f"s00_seed,{g}"]
        print(f"== {g}", flush=True)
        subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference", required=True)
    ap.add_argument("--out", default="tests/golden")
    ap.add_argument("--groups", default="")
    ap.add_argument("--check", action="store_true", help="record twice in separate processes and compare")
    a = ap.parse_args()
    reference = Path(a.reference).resolve()
    steps_dir = Path(__file__).resolve().parent / "golden_steps"
    out = Path(a.out).resolve()
    wanted = set(filter(None, a.groups.split(",")))
    if not wanted:
        if a.check:
            import filecmp
            run_all(reference, steps_dir, out)
            run_all(reference, steps_dir, out.with_name(out.name + "_check"))
            diff = filecmp.dircmp(out, out.with_name(out.name + "_check"))
            bad = []
            for g in diff.common_dirs:
                d = filecmp.dircmp(out / g, out.with_name(out.name + "_check") / g)
                bad += [f"{g}/{n}" for n in d.diff_files + d.left_only + d.right_only]
            shutil.rmtree(out.with_name(out.name + "_check"), ignore_errors=True)
            print("NOT DETERMINISTIC: " + ", ".join(bad) if bad else "deterministic: two full recordings identical")
            sys.exit(1 if bad else 0)
        run_all(reference, steps_dir, out)
        return
    records, snap = record(reference, steps_dir, wanted)
    out.mkdir(parents=True, exist_ok=True)
    (out / "requests.json").write_text(json.dumps(records, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (out / "db_snapshot.json").write_text(json.dumps(snap, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    statuses = {}
    for r in records:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    print(f"recorded {len(records)} requests, {sum(len(v) for v in snap.values())} rows in {len(snap)} tables; statuses {statuses}")


if __name__ == "__main__":
    main()
