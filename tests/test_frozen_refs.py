"""The reference checkouts against the frozen commits (scripts/frozen_refs.py), used by the preflight and the tests."""

import importlib.util
import json
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def frozen_refs():
    spec = importlib.util.spec_from_file_location(
        "frozen_refs_under_test", REPO_ROOT / "scripts" / "frozen_refs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(path, *args):
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def _repo(path, files=1):
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    (path / "f.txt").write_text("a")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "one")
    (path / "f.txt").write_text("b")
    _git(path, "commit", "-q", "-am", "two")
    return subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True
    ).stdout.strip()


def test_the_frozen_commits_are_the_ones_of_the_provenance_table(frozen_refs):
    table = (REPO_ROOT / "docs" / "provenance.md").read_text(encoding="utf-8")
    for repo, commit in frozen_refs.frozen().items():
        assert f"| {repo} | " in table or f"| {repo}" in table
        assert f"`{commit}`" in table, f"{repo} {commit} is not used by any row of the table"
    assert {"YServerReddit", "YClientReddit", "YSimulator"} <= set(frozen_refs.frozen())


def test_states_ok_mismatch_modified_absent(frozen_refs, tmp_path, monkeypatch):
    head = _repo(tmp_path / "YSimulator")
    _repo(tmp_path / "YClientReddit")  # another commit than the frozen one
    modified = _repo(tmp_path / "YServerReddit")
    (tmp_path / "YServerReddit" / "f.txt").write_text("changed")
    monkeypatch.setattr(
        frozen_refs,
        "frozen",
        lambda: {
            "YSimulator": head,
            "YClientReddit": "0000000",
            "YServerReddit": modified,
            "YDating": "7279981",
        },
    )
    rows = {r["repo"]: r for r in frozen_refs.inspect_all(tmp_path)}
    assert [
        rows[k]["state"] for k in ("YSimulator", "YClientReddit", "YServerReddit", "YDating")
    ] == [
        "ok",
        "mismatch",
        "modified",
        "absent",
    ]
    text = " | ".join(frozen_refs.problems(list(rows.values())))
    assert "0000000" in text and "f.txt" in text and "YDating" not in text
    assert "checkout 0000000" in text  # the message says what to run


def test_the_json_is_well_formed():
    data = json.loads((REPO_ROOT / "docs" / "parity" / "frozen_references.json").read_text())
    assert all(len(v) == 7 for k, v in data.items() if not k.startswith("_"))
