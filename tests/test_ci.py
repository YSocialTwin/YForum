"""F1: the GitHub workflow runs lint and the tests that need no cluster; the code stays Python 3.10 compatible."""

import ast
import re
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
CI_SELECTION = "unit or integration"


def _workflow():
    return WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_runs_lint_and_the_tests_without_a_cluster():
    text = _workflow()
    for tool in ("flake8", "black --check", "isort --check-only"):
        assert tool in text
    assert f'-m "{CI_SELECTION}"' in text
    assert "-m ray" not in text and "-m integration" not in text.replace(CI_SELECTION, "")


def test_the_workflow_covers_python_3_10_and_the_development_branch():
    text = _workflow()
    assert '"3.10"' in text
    assert "yforum/**" in text


def test_the_ci_selection_never_collects_a_ray_test():
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-o",
            "addopts=",
            "-m",
            CI_SELECTION,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    ).stdout
    assert "test_empty_cycle" not in out
    assert re.search(r"\d+/\d+ tests collected", out)


def test_the_default_run_excludes_the_ray_tests():
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    ).stdout
    assert "test_empty_cycle" not in out


def test_a_test_without_a_kind_marker_is_refused(tmp_path):
    """The conftest hook, loaded as a plugin on a scratch test file, stops the collection."""
    (tmp_path / "test_unmarked.py").write_text("def test_nothing():\n    pass\n")
    (tmp_path / "test_marked.py").write_text(
        "import pytest\n\n\n@pytest.mark.unit\ndef test_ok():\n    pass\n"
    )
    base = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "tests.conftest"]
    base += ["-c", str(REPO_ROOT / "pytest.ini"), "--rootdir", str(tmp_path)]
    bad = subprocess.run(
        base + [str(tmp_path / "test_unmarked.py")], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert bad.returncode != 0 and "without a kind marker" in bad.stdout + bad.stderr
    good = subprocess.run(
        base + [str(tmp_path / "test_marked.py")], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert good.returncode == 0, good.stdout + good.stderr


def test_the_six_kinds_are_registered(pytestconfig):
    markers = pytestconfig.getini("markers")
    for kind in ("unit", "integration", "ray", "differential", "statistical", "perf"):
        assert any(m.startswith(kind + ":") for m in markers)


def test_sources_are_valid_python_3_10():
    skip = {".git", "__pycache__", "golden", "tools"}
    checked = 0
    for path in REPO_ROOT.rglob("*.py"):
        if skip & set(path.relative_to(REPO_ROOT).parts):
            continue
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 10))
        checked += 1
    assert checked > 20
