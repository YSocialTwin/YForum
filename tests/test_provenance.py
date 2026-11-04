"""F1: every copied file is in docs/provenance.md with its origin, commit and hash, and the hashes hold.

Files that must stay identical to the reference (prompt_store.py, protocol_tokens.py, ...) are checked by
their sha256; adapted files carry a ``# Provenance:`` header and list their changes. When the reference
checkout is present, the origin hash is checked against it too (otherwise those cases are skipped).
"""

import hashlib
import re

import pytest

from tests.conftest import REPO_ROOT, reference_root

pytestmark = pytest.mark.unit

TABLE = REPO_ROOT / "docs" / "provenance.md"
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "tools"}
ROW = re.compile(
    r"^\| `([^`]+)` \| ([^|]+) \| `([^`]+)` \| `([0-9a-f]{7,40})` \| `([0-9a-f]{64})` \| (sì|no) \| (.*) \|$"
)


def _rows():
    rows = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            rows.append(match.groups())
    return rows


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_table_is_not_empty_and_well_formed():
    table_lines = [
        ln for ln in TABLE.read_text(encoding="utf-8").splitlines() if ln.startswith("| `")
    ]
    assert table_lines and len(table_lines) == len(
        _rows()
    ), "a row of docs/provenance.md is malformed"


@pytest.mark.parametrize("row", _rows(), ids=lambda r: r[0])
def test_copied_file_is_consistent_with_its_row(row):
    file, origin_repo, origin_path, commit, origin_hash, identical, changes = row
    path = REPO_ROOT / file
    assert path.is_file(), f"{file} is listed in the provenance table but missing"
    head = path.read_text(encoding="utf-8").splitlines()[:2] if path.suffix == ".py" else []
    if identical == "sì":
        assert (
            _sha(path) == origin_hash
        ), f"{file} must stay identical to {origin_repo} {origin_path}"
        assert not (head and head[0].startswith("# Provenance:")), "an identical file has no header"
        assert changes.strip() in ("nessuna", "-")
    else:
        assert changes.strip() not in ("", "nessuna", "-"), f"{file}: list the changes"
        if path.suffix == ".py":
            assert head and head[0].startswith(
                "# Provenance:"
            ), f"{file}: missing provenance header"
            assert (
                origin_path in head[0] and commit in head[0]
            ), f"{file}: header and table disagree"


@pytest.mark.parametrize("row", _rows(), ids=lambda r: r[0])
def test_origin_hash_matches_the_reference_checkout(row):
    _, origin_repo, origin_path, _, origin_hash, _, _ = row
    reference = reference_root() / origin_repo.strip() / origin_path
    if not reference.is_file():
        pytest.skip(f"{origin_repo.strip()}/{origin_path} is not checked out (set YFORUM_REF_ROOT)")
    assert _sha(reference) == origin_hash


def test_every_file_with_a_provenance_header_is_in_the_table():
    listed = {row[0] for row in _rows()}
    missing = []
    for path in REPO_ROOT.rglob("*.py"):
        relative = path.relative_to(REPO_ROOT)
        if SKIP_DIRS & set(relative.parts):
            continue
        lines = path.read_text(encoding="utf-8").splitlines()[:1]
        if lines and lines[0].startswith("# Provenance:") and str(relative) not in listed:
            missing.append(str(relative))
    assert missing == []


def test_the_files_that_must_stay_identical_are_in_the_table():
    identical = {row[0] for row in _rows() if row[5] == "sì"}
    assert {"YForum/prompt_store.py", "YForum/protocol_tokens.py"} <= identical
