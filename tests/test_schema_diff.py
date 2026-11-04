"""F2: the schema diff has no non-allowed difference, and the allowlist file and the rules agree."""

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import schema_diff  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def results():
    return schema_diff.run(schema_diff.TARGETS, None, None)


@pytest.mark.parametrize("target", schema_diff.TARGETS)
def test_no_difference_outside_the_allowlist(results, target):
    bad = [schema_diff.describe(d) for d in results[target] if d["rule"] is None]
    assert bad == []


def test_allowlist_ids_equal_rule_ids():
    text = schema_diff.ALLOWLIST.read_text(encoding="utf-8")
    ids = re.findall(r"^\| (A-\d+) \|", text, flags=re.M)
    assert len(ids) == len(set(ids))
    assert set(ids) == set(schema_diff.RULES)


def test_every_rule_is_used(results):
    used = {d["rule"] for diffs in results.values() for d in diffs}
    assert set(schema_diff.RULES) <= used


def test_a_made_up_difference_is_not_allowed():
    ref = {
        "t": {
            "columns": {
                "c": {"type": "INTEGER", "logical": "integer", "nullable": True, "length": None}
            },
            "primary_key": [],
            "foreign_keys": [],
            "unique": [],
            "indexes": [],
            "checks": [],
        }
    }
    new = {
        "t": {
            "columns": {"c": {"type": "REAL", "logical": "real", "nullable": True, "length": None}},
            "primary_key": [],
            "foreign_keys": [],
            "unique": [],
            "indexes": [],
            "checks": [],
        }
    }
    diffs = schema_diff.compare("migrated", ref, new)
    assert [d["kind"] for d in diffs] == ["column_type"] and diffs[0]["rule"] is None


def test_main_exit_codes(capsys):
    assert schema_diff.main(["--quiet"]) == 0
