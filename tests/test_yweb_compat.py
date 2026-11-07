"""F2: YWeb's queries on a YForum database (the decisive finding of gate G2).

Thirty-one queries of YWeb, re-implemented in SQLAlchemy Core (``tests/yweb_core.py``; YWeb is not imported), run on a
reference-schema database and on a YForum database with the same rows; the results are compared modulo the id mapping
and each query is classified (same, order, different, error). The declared verdicts (``EXPECTED``) are what
``tests/parity/yweb_compat.md`` reports. Four flavours: SQLite and PostgreSQL, with the ids of a converted database (they
keep the order of the old integers) and with new ids (no order).

The tests that read the YWeb checkout (``YFORUM_REF_ROOT/yweb``) skip without it; PostgreSQL tests skip without a server.
"""

import json
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests import yweb_core as core
from tests.conftest import reference_root
from tests.pghelper import _postgres_url
from tests.refdb import create_reference_db, populate
from YForum import ids
from YForum.utils import legacy_convert as lc
from YForum.YServer.classes.sequences import forget

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import extract_yweb_queries as inventory  # noqa: E402
import gen_yweb_adaptation  # noqa: E402
import gen_yweb_compat  # noqa: E402

pytestmark = pytest.mark.integration


def _yweb_root() -> Path:
    root = reference_root() / "yweb"
    if not (root / "y_web").is_dir():
        pytest.skip("YWeb is not checked out (set YFORUM_REF_ROOT)")
    return root


@pytest.fixture(scope="module")
def reference_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("yweb") / "reference.db"
    conn = create_reference_db(path)
    populate(conn)
    conn.close()
    return path


@pytest.fixture(scope="module")
def sqlite_reference(reference_file):
    engine = create_engine(f"sqlite:///{reference_file}")
    assert core.apply_yweb_ensure(engine) is None
    return engine


def _yforum_sqlite(tmp_path_factory, reference_file, native):
    path = tmp_path_factory.mktemp("yforum") / "yforum.db"
    engine = create_engine(f"sqlite:///{path}")
    report = lc.convert(reference_file, engine, id_mapper=core.native_id if native else None)
    assert report["tables"]["post"]["inserted"] == 60
    assert core.apply_yweb_ensure(engine) is None  # YWeb's schema ensure succeeds on SQLite
    return engine


@pytest.mark.parametrize("native", [False, True], ids=["converted", "new"])
def test_declared_verdicts_on_sqlite(tmp_path_factory, reference_file, sqlite_reference, native):
    flavour = "sqlite_native" if native else "sqlite_migrated"
    engine = _yforum_sqlite(tmp_path_factory, reference_file, native)
    try:
        results = core.compare_all(sqlite_reference, engine, core.QUERIES, native)
    finally:
        forget(engine)
        engine.dispose()
    got = {
        k: (v["verdict"], v["yforum"][1] if v["yforum"][0] == "error" else "")
        for k, v in results.items()
    }
    assert got == core.EXPECTED[flavour]


@pytest.fixture(scope="module")
def postgres_server(tmp_path_factory):
    url, stop = _postgres_url(tmp_path_factory)
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - environment
        pytest.skip(f"PostgreSQL not tested: cannot connect ({exc})")

    def database(name):
        with engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        return create_engine(make_url(url).set(database=name))

    yield database
    engine.dispose()
    if stop:
        import subprocess

        subprocess.run([stop[0], "-D", stop[1], "-m", "immediate", "stop"], capture_output=True)


@pytest.mark.parametrize("native", [False, True], ids=["converted", "new"])
def test_declared_verdicts_on_postgresql(postgres_server, reference_file, native):
    flavour = "pg_native" if native else "pg_migrated"
    reference = postgres_server("yweb_reference")
    core.copy_reference_to(reference, reference_file)
    assert core.apply_yweb_ensure(reference) is None
    engine = postgres_server("yweb_yforum_new" if native else "yweb_yforum_converted")
    lc.convert(reference_file, engine, id_mapper=core.native_id if native else None)
    # YWeb's schema ensure fails on YForum: the foreign key of reply_inbox_state to a varchar id
    failure = core.apply_yweb_ensure(engine)
    assert failure is not None and "cannot be implemented" in failure
    try:
        results = core.compare_all(reference, engine, core.QUERIES, native)
    finally:
        forget(engine)
        engine.dispose()
        reference.dispose()
    got = {
        k: (v["verdict"], v["yforum"][1] if v["yforum"][0] == "error" else "")
        for k, v in results.items()
    }
    assert got == core.EXPECTED[flavour]


def test_every_query_is_declared_and_explained():
    keys = [q.key for q in core.QUERIES]
    assert len(keys) == len(set(keys)) == 31
    assert set(core.NOTES) == set(keys)
    for flavour in gen_yweb_compat.FLAVOURS:
        assert set(core.EXPECTED[flavour]) == set(keys)
    assert all(q.source and q.description for q in core.QUERIES)


def test_the_reference_runs_every_query_on_both_dialect_free_data(sqlite_reference):
    """On the reference itself nothing raises: a verdict 'error' is always the fault of the YForum side."""
    ref_ctx, _ = core.contexts()
    for query in core.QUERIES:
        status, _ = core.run_one(sqlite_reference, query, ref_ctx)
        assert status == "ok", query.key


def test_max_of_uuid_is_not_the_latest():
    """``func.max(Reactions.id)`` picks the latest reaction only while ids grow: UUIDs do not."""
    ids.configure(3, 0)
    made = [ids.new_id() for _ in range(40)]
    assert max(made) != made[-1]
    assert sorted(made) != made  # no order at all


def test_the_sentinel_is_a_string_so_python_comparisons_with_minus_one_are_wrong():
    assert "-1" != -1 and "-1" not in (
        -1,
        None,
    )  # the Python side of YWeb's `comment_to not in (-1, None)`


def test_converted_ids_keep_the_order_of_the_old_integers():
    from YForum.legacy_ids import legacy_id

    values = [legacy_id("post", n) for n in range(1, 200)]
    assert values == sorted(values)  # why 'converted ids' behave like the reference


# --------------------------------------------------------------------- with the YWeb checkout


def test_the_yweb_ensure_that_the_tests_apply_is_the_one_of_the_checkout():
    root = _yweb_root()
    import ast

    tree = ast.parse(
        (root / "y_web" / "src" / "experiment" / "schema.py").read_text(encoding="utf-8")
    )
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass

    def squash(sql):
        return re.sub(r"\s+\)", ")", re.sub(r"\s+", " ", sql)).strip()

    for dialect, tables in (("sqlite", "_SQLITE_TABLES"), ("postgresql", "_POSTGRES_TABLES")):
        assert squash(values[tables]["reply_inbox_state"]) == squash(
            core.YWEB_REPLY_INBOX_DDL[dialect]
        )
    for table, columns in core.YWEB_ENSURE_COLUMNS.items():
        for name, (lite, pg) in columns.items():
            if table in values["_SQLITE_COLUMNS"] and name in values["_SQLITE_COLUMNS"][table]:
                assert (
                    values["_SQLITE_COLUMNS"][table][name]
                    .split()[0]
                    .upper()
                    .startswith(lite.split("(")[0])
                )
            if table in values["_POSTGRES_COLUMNS"] and name in values["_POSTGRES_COLUMNS"][table]:
                assert (
                    values["_POSTGRES_COLUMNS"][table][name]
                    .split()[0]
                    .upper()
                    .startswith(pg.split("(")[0])
                )


def test_the_inventory_of_queries_is_current():
    root = _yweb_root()
    rows = inventory.scan(root)
    text_ = inventory.markdown(rows, inventory.experiment_models(root))
    assert (REPO / "tests" / "parity" / "yweb_queries.md").read_text(encoding="utf-8") == text_
    assert len(rows) > 500 and any(r["tags"] for r in rows)


def test_the_inventory_finds_the_patterns_the_curated_queries_rely_on():
    root = _yweb_root()
    rows = inventory.scan(root)
    by_function = {}
    for row in rows:
        by_function.setdefault((row["file"], row["function"]), set()).update(row["tags"])
    assert (
        "INT_CAST" in by_function[("y_web/src/forum/service/queries.py", "_fetch_report_count_map")]
    )
    assert (
        "SENTINEL" in by_function[("y_web/src/forum/service/queries.py", "_comment_count_subquery")]
    )
    assert "MAX_ID" in by_function[("y_web/src/forum/service/queries.py", "_viewer_vote_subquery")]
    assert "ORDER_BY_ID" in by_function[("y_web/src/data_access/posts.py", "get_user_recent_posts")]
    assert "INSERT_AUTOID" in by_function[("y_web/src/forum/actions/reactions.py", "apply_vote")]
    # every YWeb source file named by a curated query exists
    for query in core.QUERIES:
        file = query.source.split(":")[0]
        assert (root / file).exists(), file


def test_the_compatibility_report_is_current():
    root = _yweb_root()
    assert (REPO / "tests" / "parity" / "yweb_compat.md").read_text(
        encoding="utf-8"
    ) == gen_yweb_compat.render(root)


def test_the_f12_adaptation_checklist_is_current_and_lists_every_tagged_statement():
    root = _yweb_root()
    text = gen_yweb_adaptation.render(root)
    assert (REPO / "tests" / "parity" / "yweb_adaptation_f12.md").read_text(
        encoding="utf-8"
    ) == text
    tagged = [r for r in inventory.scan(root) if r["tags"]]
    assert len(tagged) == 263 and all(
        f"line {r['line']}, `{r['function']}`" in text for r in tagged
    )


def test_no_column_of_the_reference_is_missing_and_the_type_changes_are_the_id_columns():
    root = _yweb_root()
    report = gen_yweb_compat.column_report(root)
    assert report["missing_only_in_yforum"] == []
    assert sorted(report["missing_in_both"]) == [
        "post.created_at",
        "user_mgmt.activity_profile",
        "user_mgmt.archetype",
    ]
    assert report["tables_owned_by_yweb"] == [
        "forum_chat_messages",
        "forum_chat_sessions",
        "reply_inbox_state",
    ]
    assert report["type_changed"]  # the no-go criterion of G2: the ids are strings
    changed = {item.split(":")[0] for item in report["type_changed"]}
    allowed = json.loads(
        (REPO / "tests" / "parity" / "ref_schema" / "migrated_federation.json").read_text()
    )["tables"]
    for where in changed:
        table, column = where.split(".")
        assert (
            allowed[table]["columns"][column]["logical"] == "integer"
        ), where  # all of them were integers
