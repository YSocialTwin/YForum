"""scripts/gate_preflight.py: the environment check that runs before a gate."""

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gate_preflight  # noqa: E402

pytestmark = pytest.mark.unit


class _Models(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"data": [{"id": "tiny:latest"}, {"id": "qwen3:4b-instruct"}]}).encode()
        self.send_response(200 if self.path.endswith("/models") else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def endpoint():
    server = HTTPServer(("127.0.0.1", 0), _Models)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def test_the_listed_model_is_found_with_or_without_latest(endpoint):
    assert gate_preflight.check_endpoint(endpoint, "qwen3:4b-instruct") is None
    assert gate_preflight.check_endpoint(endpoint, "tiny") is None


def test_an_unlisted_model_names_what_the_endpoint_lists(endpoint):
    reason = gate_preflight.check_endpoint(endpoint, "nope")
    assert "does not list the model 'nope'" in reason and "qwen3:4b-instruct" in reason


def test_a_dead_endpoint_is_reported():
    assert "does not answer" in gate_preflight.check_endpoint("http://127.0.0.1:9/v1", "x")


def test_missing_modules_are_named():
    assert gate_preflight.missing_modules({"os": "os", "no_such_module_xyz": "nosuch"}) == [
        "no_such_module_xyz (nosuch)"
    ]


def test_the_preflight_fails_with_exit_3_and_one_message_on_a_bad_endpoint():
    env = {
        "PATH": "/usr/bin:/bin",
        "YF_G6_LLM_URL": "http://127.0.0.1:9/v1",
        "YF_G6_LLM_MODEL": "x",
    }
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "gate_preflight.py"), "G6"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.returncode == 3
    assert "PREFLIGHT FAILED" in result.stderr and "requirements-reference.txt" in result.stderr


def test_the_modules_of_the_requirement_files_are_the_ones_checked():
    reference = (REPO_ROOT / "requirements-reference.txt").read_text().lower()
    for package in (
        "flask",
        "vadersentiment",
        "nltk",
        "feedparser",
        "beautifulsoup4",
        "psutil",
        "networkx",
    ):
        assert package in reference
