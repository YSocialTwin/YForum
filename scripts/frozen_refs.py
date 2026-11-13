"""Where the reference checkouts are and whether they are the frozen ones (D-2). Standard library only.

    python scripts/frozen_refs.py [--root <folder with the reference checkouts>]

Prints one line per reference repository (found commit, expected commit, changed tracked files) and exits 1 when a
checkout that is present is not at its frozen commit or has tracked files modified; absent checkouts are reported but
are not an error (the checks that need them are then skipped, as the tests say).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FROZEN = REPO / "tests" / "parity" / "frozen_references.json"


def frozen():
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def reference_root(root=None) -> Path:
    return Path(root or os.environ.get("YFORUM_REF_ROOT") or REPO.parent)


def _git(path, *args):
    done = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return done.stdout.rstrip("\n") if done.returncode == 0 else None


def inspect_all(root=None):
    """``[{repo, path, expected, found, changed, state}]``; state is ok, absent, not-git, mismatch or modified."""
    base = reference_root(root)
    rows = []
    for repo, expected in frozen().items():
        path = base / repo
        row = {"repo": repo, "path": str(path), "expected": expected, "found": None, "changed": []}
        if not path.is_dir():
            row["state"] = "absent"
        else:
            found = (_git(path, "rev-parse", "--short=7", "HEAD") or "").strip() or None
            if found is None:
                row["state"] = "not-git"
            else:
                row["found"] = found
                status = _git(path, "status", "--short", "--untracked-files=no") or ""
                row["changed"] = [line[3:] for line in status.splitlines() if line.strip()]
                if not found.startswith(expected[:7]):
                    row["state"] = "mismatch"
                elif row["changed"]:
                    row["state"] = "modified"
                else:
                    row["state"] = "ok"
        rows.append(row)
    return rows


def describe(row) -> str:
    state = row["state"]
    if state == "ok":
        return f"{row['repo']}: {row['found']} (frozen commit), clean"
    if state == "absent":
        return (
            f"{row['repo']}: not checked out at {row['path']} (the checks that need it are skipped)"
        )
    if state == "not-git":
        return f"{row['repo']}: {row['path']} is not a git checkout; cannot tell its commit"
    if state == "mismatch":
        return (
            f"{row['repo']}: found commit {row['found']} but the frozen commit is {row['expected']}"
            f" ({row['path']}); check it out: git -C {row['path']} checkout {row['expected']}"
        )
    return (
        f"{row['repo']}: commit {row['found']} is the frozen one but {len(row['changed'])} tracked file(s) "
        f"are modified: {', '.join(row['changed'][:6])}"
    )


def problems(rows):
    return [describe(r) for r in rows if r["state"] in ("mismatch", "modified")]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    args = parser.parse_args(argv)
    rows = inspect_all(args.root)
    print(f"reference root: {reference_root(args.root)}")
    for row in rows:
        print("  " + describe(row))
    return 1 if problems(rows) else 0


if __name__ == "__main__":
    sys.exit(main())
