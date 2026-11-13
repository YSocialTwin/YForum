"""The schema snapshot helper and the frozen reference schemas (F2).

Ported in spirit from the F0 inventory checks: ``tests/parity/schema.md`` lists the 33 models of
``YServerReddit/y_server/modals.py`` and ``tests/parity/ref_schema/`` holds the physical schema of the reference
databases; the differential test regenerates them from the reference checkout and compares.
"""

import json
import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text

from tests.conftest import REPO_ROOT, reference_root
from YForum.utils.schema_snapshot import logical_type, snapshot

REF_SCHEMA = REPO_ROOT / "tests" / "parity" / "ref_schema"


@pytest.mark.unit
@pytest.mark.parametrize(
    "declared,expected",
    [
        ("INTEGER", "integer"),
        ("INT", "integer"),
        ("BIGINT", "integer"),
        ("VARCHAR", "string"),
        ("TEXT", "string"),
        ("REAL", "real"),
        ("FLOAT", "real"),
        ("BOOLEAN", "boolean"),
        ("DATETIME", "datetime"),
        ("NULLTYPE", "unknown"),
    ],
)
def test_logical_type(declared, expected):
    assert logical_type(declared) == expected


@pytest.mark.unit
def test_snapshot_describes_columns_keys_indexes_and_checks(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 's.db'}")
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE a (id VARCHAR(36) PRIMARY KEY, n INTEGER NOT NULL, t TEXT)")
        )
        conn.execute(
            text(
                "CREATE TABLE b (id INTEGER PRIMARY KEY, a_id VARCHAR(36) REFERENCES a(id), "
                "v REAL CHECK (v >= 0), UNIQUE (a_id, v))"
            )
        )
        conn.execute(text("CREATE INDEX ix_b_v ON b (v) WHERE v > 1"))
    snap = snapshot(engine)["tables"]
    assert set(snap) == {"a", "b"}
    assert snap["a"]["columns"]["id"] == {
        "type": "VARCHAR",
        "logical": "string",
        "length": 36,
        "nullable": False,
    }
    assert snap["a"]["columns"]["n"]["nullable"] is False
    assert snap["a"]["columns"]["t"]["nullable"] is True
    assert snap["b"]["foreign_keys"] == [
        {"columns": ["a_id"], "ref_table": "a", "ref_columns": ["id"]}
    ]
    assert snap["b"]["unique"][0]["columns"] == ["a_id", "v"]
    assert snap["b"]["indexes"][0]["where"] == "v > 1"
    assert snap["b"]["checks"][0]["sqltext"] == "v >= 0"


@pytest.mark.unit
def test_frozen_reference_snapshots_have_the_expected_tables():
    clean = json.loads((REF_SCHEMA / "clean.json").read_text(encoding="utf-8"))["tables"]
    migrated = json.loads((REF_SCHEMA / "migrated.json").read_text(encoding="utf-8"))["tables"]
    federation = json.loads((REF_SCHEMA / "migrated_federation.json").read_text(encoding="utf-8"))
    assert len(clean) == 22 and len(migrated) == 33 and len(federation["tables"]) == 44
    assert set(clean) < set(migrated) < set(federation["tables"])
    assert {t for t in federation["tables"] if t.startswith("federation_")} == {
        "federation_membership",
        "federation_provisioned",
        "federation_ref",
        "federation_export",
        "federation_state",
        "federation_attention",
        "federation_exposure_log",
        "federation_crosspost",
        "federation_quoted",
        "federation_topic",
        "federation_topic_origin",
    }


@pytest.mark.differential
def test_frozen_snapshots_match_the_reference(tmp_path):
    """tools/gen_ref_schema.py run on the reference checkout gives the committed snapshots."""
    reference = reference_root() / "YServerReddit"
    if not (reference / "data_schema" / "database_clean_server.db").exists():
        pytest.skip("YServerReddit is not checked out (set YFORUM_REF_ROOT)")
    env = dict(os.environ)
    env.pop("YSERVER_CONFIG", None)
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "gen_ref_schema.py"),
            str(reference),
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("clean", "migrated", "migrated_federation"):
        fresh = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
        assert fresh == json.loads((REF_SCHEMA / f"{name}.json").read_text(encoding="utf-8")), name


@pytest.mark.unit
def test_inventory_of_models_lists_33_models():
    text_value = (REPO_ROOT / "tests" / "parity" / "schema.md").read_text(encoding="utf-8")
    assert "Modelli con tabella: **33**" in text_value
