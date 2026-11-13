#!/usr/bin/env python3
"""Run a federation scenario on the reference server (YServerReddit, read-only): the oracle of the /federation/* routes (F11).

    python tools/ref_federation_worker.py REFERENCE_ROOT SCENARIO.json OUT.json

The reference serves those five routes only after ``init_federation`` (``visibility._boot()``), which needs a coordinator; here the
application is built as the reference tests build it (``tests/federation_bus_impl.py``: a clean database, users ``u1``..``u3``,
the adapter with ``accounts`` g1..g3, no gate) and the scenario is a list of steps:

    {"membership": [[global_agent_id, state, tick, reason], ...]}      applied through ``adapter.apply_membership``
    {"method": "GET", "path": "/federation/attention", "json": {...}}   one request through the Flask test client

``OUT.json`` receives the answers (``{"status", "body"}``) of the request steps, in order. Nothing under the reference folder is
written. Needs the SDK ``ysocial_federation`` on the path (exit code 3 when it is not).
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def main(argv) -> int:
    reference, scenario, out_file = Path(argv[1]).resolve(), argv[2], argv[3]
    sys.dont_write_bytecode = True
    work = Path(tempfile.mkdtemp(prefix="yf_fedref_"))
    config = json.loads(
        (reference / "config_files" / "exp_config.json").read_text(encoding="utf-8")
    )
    config.update(
        {
            "name": "oracle",
            "reset_db": "False",
            "database_uri": f"sqlite:///{work / 'database_server.db'}",
        }
    )
    (work / "exp_config.json").write_text(json.dumps(config), encoding="utf-8")
    os.environ["YSERVER_CONFIG"] = str(work / "exp_config.json")
    shutil.copyfile(
        reference / "data_schema" / "database_clean_server.db", work / "database_server.db"
    )
    os.chdir(reference)
    sys.path.insert(0, str(reference))
    try:
        import ysocial_federation  # noqa: F401
        from ysocial_federation.schemas import MembershipChange
    except ImportError:
        return 3
    from y_server import app, db
    from y_server.federation import visibility
    from y_server.federation.adapter import YServerRedditAdapter
    from y_server.modals import Interests, Rounds, User_mgmt

    app.config["TESTING"] = True
    client = app.test_client()
    client.post(
        "/change_db",
        data=json.dumps({"path": str(work / "database_server.db")}),
        content_type="application/json",
    )
    with app.app_context():
        db.create_all()
        db.session.remove()
        db.session.execute(
            db.delete(User_mgmt)
        )  # the template holds the administrator: the scenario has its own users 1..3
        for i in (1, 2, 3):
            db.session.add(
                User_mgmt(id=i, username=f"u{i}", password="x", email=f"u{i}@x.org", joined_on=0)
            )
        for iid, name in ((1, "sport"), (2, "music"), (3, "Cinema")):
            if db.session.get(Interests, iid) is None:
                db.session.add(Interests(iid=iid, interest=name))
        if db.session.scalars(db.select(Rounds)).first() is None:
            db.session.add(Rounds(day=0, hour=0))
        db.session.commit()
    adapter = YServerRedditAdapter("forum", 1, accounts={"g1": 1, "g2": 2, "g3": 3})
    app.config["federation_adapter"] = adapter
    visibility.install(app)
    results = []
    with app.app_context():
        from y_server.federation.tables import ensure_tables

        ensure_tables()
        for step in json.loads(Path(scenario).read_text(encoding="utf-8")):
            if "membership" in step:
                adapter.apply_membership([MembershipChange(*row) for row in step["membership"]])
                continue
            kwargs = {}
            if "json" in step:
                kwargs = {"data": json.dumps(step["json"]), "content_type": "application/json"}
            response = client.open(step["path"], method=step["method"], **kwargs)
            try:
                body = json.loads(response.get_data(as_text=True))
            except ValueError:
                body = None
            results.append({"status": response.status_code, "body": body})
    Path(out_file).write_text(json.dumps(results), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
