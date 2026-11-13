"""A PostgreSQL server for the tests that need one (F2).

``YFORUM_TEST_POSTGRES_URL`` names a running server (any database of it); otherwise, when ``initdb`` is available and the
tests do not run as root, a throw-away cluster is started and stopped by the caller. Without either the tests skip with
the reason.
"""

import os
import shutil
import subprocess

import pytest


def _postgres_url(tmp_path_factory):
    url = os.environ.get("YFORUM_TEST_POSTGRES_URL")
    if url:
        return url, None
    try:
        import psycopg2  # noqa: F401
    except ImportError:
        pytest.skip("PostgreSQL not tested: the psycopg2 package is not installed")
    initdb = shutil.which("initdb") or next(
        (
            p
            for p in ("/usr/lib/postgresql/16/bin/initdb", "/usr/lib/postgresql/15/bin/initdb")
            if os.path.exists(p)
        ),
        None,
    )
    if initdb is None or os.geteuid() == 0:
        pytest.skip(
            "PostgreSQL not tested: no server (set YFORUM_TEST_POSTGRES_URL, or run as a non-root user with initdb)"
        )
    data = tmp_path_factory.mktemp("pg")
    bin_dir = os.path.dirname(initdb)
    port = "54329"
    subprocess.run(
        [initdb, "-D", str(data / "d"), "-A", "trust", "-U", "postgres"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            os.path.join(bin_dir, "pg_ctl"),
            "-D",
            str(data / "d"),
            "-o",
            f"-p {port} -k {data}",
            "-w",
            "start",
        ],
        check=True,
        capture_output=True,
    )
    return f"postgresql+psycopg2://postgres@localhost:{port}/postgres", (
        os.path.join(bin_dir, "pg_ctl"),
        str(data / "d"),
    )
