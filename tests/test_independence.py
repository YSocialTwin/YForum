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
}
# a declared dependency, like the reference's ``yclient-memory`` (requirements-memory.txt): used, not copied. It must stay
# optional at import time (the reference falls back to legacy helpers without it), see the test below.
DECLARED_OPTIONAL = {"yclient_memory"}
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


def _guarded_imports(path):
    """Imports of the declared optional packages that are not inside ``try`` or a function (they would break the import)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    unguarded = []

    def visit(node, guarded):
        for child in ast.iter_child_nodes(node):
            inside = guarded or isinstance(child, (ast.Try, ast.FunctionDef, ast.AsyncFunctionDef))
            if isinstance(child, (ast.Import, ast.ImportFrom)) and not guarded:
                roots = set(imported_roots(ast.unparse(child)))
                if roots & DECLARED_OPTIONAL:
                    unguarded.append(f"{path.relative_to(REPO_ROOT)}:{child.lineno}")
            visit(child, inside)

    visit(tree, False)
    return unguarded


def test_the_declared_memory_package_is_imported_only_where_its_absence_is_handled():
    # the tests skip themselves with ``pytest.importorskip("yclient_memory")``; the package code must guard its imports
    offenders = [
        line
        for path in _python_files()
        if "tests" not in path.relative_to(REPO_ROOT).parts
        for line in _guarded_imports(path)
    ]
    assert offenders == []


def test_the_declared_memory_package_is_in_a_requirements_file():
    text = (REPO_ROOT / "requirements-memory.txt").read_text(encoding="utf-8")
    assert any(line.strip().startswith("yclient-memory") for line in text.splitlines())
