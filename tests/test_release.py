"""F1: repository hygiene: metadata, README structure, links, paths, changelog."""

import json
import re

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules"}
README_SECTIONS = [
    "Overview",
    "Features",
    "Requirements",
    "Installation",
    "Usage",
    "Configuration",
    "Documentation",
    "Testing",
    "Contributing",
    "Citation",
    "License",
]


def _files(*suffixes):
    for path in REPO_ROOT.rglob("*"):
        if path.is_file() and path.suffix in suffixes and not SKIP_DIRS & set(path.parts):
            yield path


def test_plugin_metadata():
    info = json.loads((REPO_ROOT / "meta" / "info.json").read_text(encoding="utf-8"))
    assert info["plugin_name"] == "YForum"
    assert info["group"] == "HPC"  # D-8 (the F1 text said "Forum"; see docs/decisions.md)
    assert info["version"] == "0.1.0"
    assert info["license"] == "GPL-3.0-only"
    assert info["repository_url"] == "https://github.com/YSocialTwin/YForum"


def test_package_version_matches_the_metadata():
    import YForum

    info = json.loads((REPO_ROOT / "meta" / "info.json").read_text(encoding="utf-8"))
    assert YForum.__version__ == info["version"]


def test_readme_tagline_matches_the_plugin_metadata():
    info = json.loads((REPO_ROOT / "meta" / "info.json").read_text(encoding="utf-8"))
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"> {info['description']}" in readme


def test_readme_has_the_standard_sections_in_order():
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    heads = [h for h in re.findall(r"^## (.+)$", text, re.M) if h in README_SECTIONS]
    assert heads == README_SECTIONS


def test_license_is_gpl3_and_pyproject_agrees():
    assert "GNU GENERAL PUBLIC LICENSE" in (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Version 3, 29 June 2007" in (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "GPL-3.0-only"' in pyproject
    assert 'requires-python = ">=3.10"' in pyproject


def test_changelog_has_an_unreleased_section():
    assert "## Unreleased" in (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_every_relative_link_in_markdown_resolves():
    link = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
    broken = []
    for md in _files(".md"):
        for target in link.findall(md.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if not (md.parent / target.split("#")[0]).exists():
                broken.append(f"{md.relative_to(REPO_ROOT)} -> {target}")
    assert not broken, broken


def test_no_machine_specific_absolute_paths():
    pattern = re.compile("/Us" "ers/|/ho" "me/[a-z]|/sess" "ions/|[A-Z]:\\\\Us" "ers")
    offenders = [
        str(p.relative_to(REPO_ROOT))
        for p in _files(".py", ".md", ".json", ".sh", ".txt", ".toml", ".yml", ".yaml", ".ini")
        if p.name != "test_release.py"
        and "golden" not in p.parts
        and pattern.search(p.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert not offenders, offenders


def test_every_doc_is_listed_in_the_readme():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    missing = [d.name for d in (REPO_ROOT / "docs").glob("*.md") if f"docs/{d.name}" not in readme]
    assert not missing, missing
