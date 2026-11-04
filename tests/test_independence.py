"""F1: YForum runs standalone: no run-time import of YSimulator, YSocial or the Flask reference stack."""

import ast
import re
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

FORBIDDEN_ROOTS = {
    "YSimulator",
    "YServerReddit",
    "YClientReddit",
    "YDating",
    "YPhotoSharing",
    "y_web",
    "y_server",
    "y_client",
    "YSocial",
    "y_memory_subsystem",
    "yclient_memory",
}
# tools/ is the F0 tooling that drives the frozen reference stack (record_golden.py, run_baseline.py): it imports
# the reference on purpose and is not part of the run time. Everything else is scanned.
SKIP_DIRS = {".git", "__pycache__", ".venv", "build", "dist", "golden", "tools"}


def _python_files():
    for path in REPO_ROOT.rglob("*.py"):
        if not SKIP_DIRS & set(path.relative_to(REPO_ROOT).parts):
            yield path


def imported_roots(source: str, filename: str = "<string>"):
    """Top-level module names imported by ``source`` (absolute imports only)."""
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module.split(".")[0]


def test_the_detector_sees_a_forbidden_import():
    for line in ("import y_server.routes", "from YSimulator.YServer import x", "import y_web"):
        assert set(imported_roots(line)) & FORBIDDEN_ROOTS


def test_no_import_of_the_reference_or_other_ysocial_repositories():
    offenders = {}
    for path in _python_files():
        bad = sorted(
            set(imported_roots(path.read_text(encoding="utf-8"), str(path))) & FORBIDDEN_ROOTS
        )
        if bad:
            offenders[str(path.relative_to(REPO_ROOT))] = bad
    assert offenders == {}


def test_no_hard_coded_paths_to_other_repositories():
    pattern = re.compile(r"external/(YSimulator|YServerReddit|YClientReddit|YDating)")
    offenders = []
    for path in _python_files():
        if path.name == "test_independence.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and "Provenance:" not in line:
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}")
    assert offenders == []


def test_importing_every_module_pulls_in_no_forbidden_package():
    """The run-time check: import all of YForum in a clean interpreter and look at ``sys.modules``."""
    code = (
        "import importlib, pkgutil, sys\n"
        "import YForum\n"
        "for m in pkgutil.walk_packages(YForum.__path__, 'YForum.'):\n"
        "    importlib.import_module(m.name)\n"
        f"bad = sorted({{n.split('.')[0] for n in sys.modules}} & set({sorted(FORBIDDEN_ROOTS)!r}))\n"
        "print(','.join(bad))\n"
        "sys.exit(1 if bad else 0)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
