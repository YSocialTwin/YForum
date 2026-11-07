#!/usr/bin/env python3
"""Freeze the schema of the reference (YServerReddit) as JSON snapshots (F2).

Usage: python tools/gen_ref_schema.py <YServerReddit checkout> [out_dir]

Three snapshots, all taken on a throw-away copy of ``data_schema/database_clean_server.db`` (the reference is read-only):

* ``clean``                the file as shipped, before any code touches it;
* ``migrated``             after the reference server started on it (its start-up migrations: image-post columns,
                           comment dedupe columns and indexes, moderation tables and columns) and after
                           ``db.create_all()`` (which the reference runs on demand and which adds every model that the
                           clean file lacks: memory tables, simulation_client, agent_opinion) and the memory indexes it
                           adds on first use of the memory routes;
* ``migrated_federation``  ``migrated`` plus the federation tables (``federation.tables.ensure_tables``).

The snapshots are written to ``tests/parity/ref_schema/<name>.json`` and are what ``scripts/schema_diff.py`` compares
with; with them in the repository the comparison needs no reference checkout. Deterministic output.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    reference = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else REPO / "tests" / "parity" / "ref_schema"
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(REPO))
    from sqlalchemy import create_engine

    from YForum.utils.schema_snapshot import snapshot

    tmp = Path(tempfile.mkdtemp(prefix="yforum_refschema_"))
    try:
        db_file = tmp / "ref.db"
        shutil.copyfile(reference / "data_schema" / "database_clean_server.db", db_file)

        engine = create_engine(f"sqlite:///{db_file}")
        snapshots = {"clean": snapshot(engine)}
        engine.dispose()

        cfg = json.loads((reference / "config_files" / "exp_config.json").read_text(encoding="utf-8"))
        cfg.update({"name": "schema", "reset_db": "False", "database_uri": f"sqlite:///{db_file}"})
        cfg_path = tmp / "exp_config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        os.environ["YSERVER_CONFIG"] = str(cfg_path)
        os.chdir(reference)
        sys.path.insert(0, str(reference))

        import y_server  # noqa: E402  (runs the reference start-up migrations on the copy)
        from y_server import app, db  # noqa: E402

        with app.app_context():
            db.create_all()
            # the memory indexes the reference adds the first time a memory route is used (``_ensure_memory_schema``;
            # the indexer thread it also starts is not needed here)
            from y_server.routes import content_management

            content_management._ensure_memory_schema_evolution()
            snapshots["migrated"] = snapshot(db.engine)
            from y_server.federation.tables import ensure_tables

            ensure_tables()
            snapshots["migrated_federation"] = snapshot(db.engine)
            db.session.remove()
            db.engine.dispose()
        del y_server
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, data in snapshots.items():
        path = out / f"{name}.json"
        path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{path.name}: {len(data['tables'])} tables")
    return 0


if __name__ == "__main__":
    sys.exit(main())
