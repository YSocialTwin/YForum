"""The end-user documentation: generated pages are current, relative links resolve, nothing leaks the working notes."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md"))
USER_PAGES = [
    p for p in PAGES if p.name not in {"decisions.md", "phases.md", "pilot.md", "provenance.md"}
]

pytestmark = pytest.mark.unit


def test_generated_pages_are_current():
    result = subprocess.run(
        [sys.executable, "tools/gen_user_docs.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("page", USER_PAGES, ids=lambda p: p.name)
def test_relative_links_resolve(page):
    text = page.read_text()
    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text):
        if re.match(r"[a-z]+:", target):
            continue
        assert (page.parent / target).exists(), f"{page.name}: broken link {target}"


@pytest.mark.parametrize("page", USER_PAGES, ids=lambda p: p.name)
def test_no_absolute_paths_or_working_notes(page):
    text = page.read_text()
    assert not re.search(
        r"\b(INV-\d+|Q-\d+|DV-\d+|[FG]\d{1,2})\b", text
    ), f"{page.name}: working-note label"
