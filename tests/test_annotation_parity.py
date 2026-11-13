"""scripts/annotation_parity.py: the corpus, the exit codes, and that a difference or a skip is reported as such."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration

SCRIPT = REPO_ROOT / "scripts" / "annotation_parity.py"
REFERENCE = Path(os.environ.get("YFORUM_REF_ROOT") or REPO_ROOT.parent) / "YServerReddit"

FAKE_DETOXIFY = """
import hashlib, sys

DIFFERENT = {different}


class Detoxify:
    def __init__(self, name):
        self.name = name

    def predict(self, text):
        salt = sys.argv[0] if DIFFERENT else ""
        digest = hashlib.sha256((salt + text).encode()).digest()
        keys = ["toxicity", "severe_toxicity", "obscene", "threat", "insult", "identity_attack", "sexual_explicit"]
        return {{k: digest[i] / 255 for i, k in enumerate(keys)}}
"""


def run(tmp_path, fake=None):
    env = dict(os.environ, YSOCIAL_MODEL_CACHE_DIR=str(tmp_path / "cache"))
    if fake is not None:
        package = tmp_path / "fake"
        package.mkdir()
        (package / "detoxify.py").write_text(FAKE_DETOXIFY.format(different=fake), encoding="utf-8")
        env["PYTHONPATH"] = str(package) + os.pathsep + env.get("PYTHONPATH", "")
    out = tmp_path / "report.json"
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--reference-root", str(REFERENCE), "--json", str(out)],
        capture_output=True,
        text=True,
        env=env,
    )
    return done, (json.loads(out.read_text()) if out.exists() else None)


needs_reference = pytest.mark.skipif(
    not (REFERENCE / "y_server").exists(), reason="the reference checkouts are not available"
)


def test_the_corpus_has_at_least_200_texts_in_english_and_italian():
    corpus = json.loads((REPO_ROOT / "tests" / "golden" / "annotation_corpus.json").read_text())
    langs = [t["lang"] for t in corpus["texts"]]
    assert len(langs) >= 200 and langs.count("en") >= 100 and langs.count("it") >= 100
    assert len({t["id"] for t in corpus["texts"]}) == len(langs)


def test_the_corpus_is_the_generated_one():
    done = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "gen_annotation_corpus.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr


@needs_reference
def test_without_the_model_package_the_run_is_open_not_green(tmp_path):
    try:
        import detoxify  # noqa: F401

        pytest.skip("detoxify is installed here")
    except ImportError:
        pass
    done, report = run(tmp_path)
    assert done.returncode == 2, done.stdout + done.stderr
    assert report["differences"] == 0 and report["skipped"] == ["toxicity_model"]
    assert "gate stays open" in report["verdict"]


@needs_reference
def test_with_a_model_package_every_check_runs_and_there_are_no_differences(tmp_path):
    done, report = run(tmp_path, fake=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert report["skipped"] == [] and report["differences"] == 0
    assert any(r["check"] == "toxicity_model" and r["status"] == "EXECUTED" for r in report["rows"])


@needs_reference
def test_a_difference_in_the_model_scores_is_reported(tmp_path):
    done, report = run(
        tmp_path, fake=True
    )  # the fake model answers differently in the two processes
    assert done.returncode == 1
    assert report["differences"] > 0
    assert [r["check"] for r in report["rows"] if r["differences"]] == ["toxicity_model"]


def test_a_missing_reference_is_not_executed(tmp_path):
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--reference-root", str(tmp_path / "nothing")],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 3 and "NOT EXECUTED" in done.stderr
