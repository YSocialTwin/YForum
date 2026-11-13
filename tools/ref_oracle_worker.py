#!/usr/bin/env python3
"""Run requests against the reference server (YServerReddit, read-only) on a private database: the oracle of F4.

    python tools/ref_oracle_worker.py REFERENCE_ROOT DATABASE.db REQUESTS.json OUT.json

``REQUESTS.json`` is a list of ``{"method": "POST", "path": "/read", "json": {...}}``; ``OUT.json`` receives, in the same
order, ``{"status": int, "body": <json or null for an HTML page>, "ms": float}`` where ``ms`` is the wall time of the
request through the Flask test client (the whole route, JSON logging included).

The reference is imported in this process on a database that already holds the data (an explicit ``sqlite:`` URI: the
reference neither copies nor resets it). Nothing under the reference folder is written (no byte-code, the log goes
beside the database). One process serves one database: the reference keeps its application in module globals.

``YF_ORACLE_APP_CONFIG``: a JSON object merged into ``app.config`` (the annotation flags, which ``wsgi.py`` sets in the reference).

``YF_ORACLE_SQLITE_RANDOM_SEED``: when set, SQLite's ``random()`` is replaced on every connection by a seeded stream, so a
run that depends on ``ORDER BY random()`` can be repeated; the tests compare the random parts by set membership.
"""

import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path


def main(argv) -> int:
    reference, database, requests_file, out_file = argv[1:5]
    reference = Path(reference).resolve()
    work = Path(tempfile.mkdtemp(prefix="yf_oracle_"))
    config = json.loads(
        (reference / "config_files" / "exp_config.json").read_text(encoding="utf-8")
    )
    config.update({"name": "oracle", "reset_db": "False", "database_uri": f"sqlite:///{database}"})
    (work / "exp_config.json").write_text(json.dumps(config), encoding="utf-8")
    os.environ["YSERVER_CONFIG"] = str(work / "exp_config.json")
    os.chdir(reference)
    sys.path.insert(0, str(reference))
    sys.dont_write_bytecode = True

    from y_server import app, db  # noqa: E402  (after the environment is set)

    extra = os.environ.get("YF_ORACLE_APP_CONFIG")
    if extra:  # e.g. {"sentiment_annotation": true}: the flags the reference reads from app.config (F7)
        app.config.update(json.loads(extra))

    seed = os.environ.get("YF_ORACLE_SQLITE_RANDOM_SEED")
    if seed is not None:
        from sqlalchemy import event

        stream = random.Random(int(seed))
        with app.app_context():
            engine = db.engine

            @event.listens_for(engine, "connect")
            def _seed_random(dbapi_connection, _record):
                dbapi_connection.create_function(
                    "random", 0, lambda: stream.randint(-(2**62), 2**62), deterministic=False
                )

    requests = json.loads(Path(requests_file).read_text(encoding="utf-8"))
    client = app.test_client()
    results = []
    for item in requests:
        kwargs = {}
        if "json" in item:
            kwargs = {"data": json.dumps(item["json"]), "content_type": "application/json"}
        started = time.perf_counter()
        response = client.open(item["path"], method=item.get("method", "POST"), **kwargs)
        elapsed = (time.perf_counter() - started) * 1000.0
        raw = response.get_data(as_text=True)
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        results.append({"status": response.status_code, "body": body, "ms": elapsed})
    Path(out_file).write_text(json.dumps(results), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
