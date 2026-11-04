"""Helpers of the ray-marked tests: run the real entry points, read their logs, look for orphan Ray processes."""

import json
import re
import signal
import sqlite3
import subprocess
import sys
import time

from tests.conftest import REPO_ROOT

MARKERS = ("ray_config.temp", "ray_namespace.temp", "ray_ready.temp")
RAY_PROCESS = re.compile(
    r"raylet|gcs_server|ray::|default_worker\.py|ray/dashboard|log_monitor|runtime_env_agent|autoscaler/_private/monitor"
)


def ray_processes():
    """{pid: command line} of the Ray system processes and workers running on this machine."""
    out = subprocess.run(
        ["ps", "-eo", "pid=,stat=,args="], capture_output=True, text=True, check=True
    ).stdout
    found = {}
    for line in out.splitlines():
        pid, stat, args = line.strip().split(None, 2)
        if stat.startswith("Z"):  # a zombie is not running; its parent has not reaped it yet
            continue
        if RAY_PROCESS.search(args) and "ps -eo" not in args:
            found[int(pid)] = args
    return found


def wait_for_no_new_ray_processes(before, timeout=60):
    """Poll until every Ray process that was not there ``before`` is gone; return the survivors."""
    deadline = time.monotonic() + timeout
    while True:
        survivors = {p: a for p, a in ray_processes().items() if p not in before}
        if not survivors or time.monotonic() > deadline:
            return survivors
        time.sleep(0.5)


class RunningServer:
    """run_server.py in a subprocess, stopped with SIGTERM when the block ends."""

    def __init__(self, folder):
        self.folder = folder
        self.process = None
        self.returncode = None

    def __enter__(self):
        for name in MARKERS:
            (self.folder / name).unlink(missing_ok=True)
        self.process = subprocess.Popen(
            [sys.executable, "run_server.py", "--config", str(self.folder)],
            cwd=REPO_ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 120
        while not (self.folder / "ray_ready.temp").exists():
            assert self.process.poll() is None, "the server exited before it was ready"
            assert time.monotonic() < deadline, "the server was not ready in 120 seconds"
            time.sleep(0.25)
        return self

    def __exit__(self, *exc):
        self.process.send_signal(signal.SIGTERM)
        try:
            self.returncode = self.process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.returncode = self.process.wait()


def start_client(folder, name=None):
    command = [sys.executable, "run_client.py", "--config", str(folder)]
    if name:
        command += ["--client-name", name]
    return subprocess.Popen(
        command, cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )


def rounds(folder):
    with sqlite3.connect(folder / "database_server.db") as connection:
        return connection.execute("select day, hour from rounds order by day, hour").fetchall()


def request_log(folder):
    lines = (folder / "logs" / "_server.log").read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def execution_log(folder, client):
    return (folder / "logs" / f"{client}_execution.log").read_text()


def summary(folder, client):
    return json.loads((folder / f"client_summary_{client}.json").read_text())
