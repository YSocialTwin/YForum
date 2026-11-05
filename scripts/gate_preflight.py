#!/usr/bin/env python3
"""Checks, before a gate runs anything, that this environment can run it. Standard library only.

    python scripts/gate_preflight.py G6

Exit 0: ready. Exit 3: not ready, with ONE message that says what to do; nothing has run and no report was written.
It checks the interpreter (>= 3.10), the modules the gate imports (base list for G1-G2, the full list from G3 on: the
reference runs need Flask, vaderSentiment and the other packages of ``requirements-reference.txt``), prints the git state
of the working tree, for G9 whether the optional memory engine (yclient_memory) and the embedding model of Ollama are there
(their absence is reported, never fatal: the checks that need them are SKIPPED and G9 stays open), and, for G6 with ``YF_G6_LLM_URL``, that the endpoint lists the model ``YF_G6_LLM_MODEL``
(``GET <url>/models``, the OpenAI-compatible listing that Ollama, vLLM and llama.cpp serve).
"""

import importlib
import importlib.util
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASE = {
    "pytest": "pytest",
    "hypothesis": "hypothesis",
    "ray": "ray",
    "sqlalchemy": "SQLAlchemy",
    "jsonschema": "jsonschema",
    "numpy": "numpy",
    "requests": "requests",
    "faker": "Faker",
}
FULL = {
    **BASE,
    "flask": "Flask",
    "flask_login": "Flask-Login",
    "flask_sqlalchemy": "Flask-SQLAlchemy",
    "flask_wtf": "Flask-WTF",
    "vaderSentiment": "vaderSentiment",
    "nltk": "nltk",
    "networkx": "networkx",
    "feedparser": "feedparser",
    "bs4": "beautifulsoup4",
    "psutil": "psutil",
}


# packages a gate can run without, but whose absence keeps it open (the check that needs them is SKIPPED)
OPTIONAL = {
    "G7": {
        "detoxify": "detoxify (pulls torch and transformers; the model weights are downloaded on first use)",
        "torch": "torch",
    },
    "G9": {
        "yclient_memory": "yclient-memory (pip install -r requirements-memory.txt), the agent memory engine the reference declares",
        "ollama": "ollama (pip install ollama), the client of the embedding model",
    },
}


def missing_modules(modules):
    missing = []
    for module, package in modules.items():
        try:
            importlib.import_module(module)
        except (
            Exception
        ):  # not installed, or installed and broken: either way the gate cannot use it
            missing.append(f"{module} ({package})")
    return missing


def git_state():
    def git(*args):
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True).stdout

    commit = git("rev-parse", "--short", "HEAD").strip() or "unknown"
    changed = [
        line for line in git("status", "--porcelain", "--untracked-files=no").splitlines() if line
    ]
    return commit, changed


def check_endpoint(url, model):
    """None when ``<url>/models`` answers and lists ``model``; else the reason."""
    target = url.rstrip("/") + "/models"
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({})
    )  # a local model is never behind the proxy
    try:
        with opener.open(target, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return f"{target} does not answer ({exc})"
    names = [item.get("id", "") for item in data.get("data", []) if isinstance(item, dict)]
    if model not in names and f"{model}:latest" not in names:
        return f"the endpoint {url} does not list the model {model!r} (it lists: {', '.join(names) or 'nothing'})"
    return None


def check_ollama_embeddings(url, model):
    """None when Ollama at ``url`` answers and has ``model`` (``GET <url>/api/tags``); else the reason."""
    host = url.rstrip("/")
    if host.endswith("/v1"):
        host = host[:-3]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(host + "/api/tags", timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return f"Ollama at {host} does not answer ({exc})"
    names = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
    if not any(n == model or n.startswith(model + ":") for n in names):
        return f"Ollama at {host} does not have the model {model!r} (it has: {', '.join(names) or 'nothing'}): ollama pull {model}"
    return None


def reference_checks():
    """The reference checkouts against the frozen commits: ``{"lines": [...], "problems": [...]}``."""
    spec = importlib.util.spec_from_file_location(
        "frozen_refs", REPO / "scripts" / "frozen_refs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = module.inspect_all()
    return {"lines": [module.describe(r) for r in rows], "problems": module.problems(rows)}


def sdk_message() -> str:
    """The optional federation SDK (ysocial_federation) and the checkout of YSimulator, for G11: never fatal."""
    root = Path(os.environ.get("YFORUM_REF_ROOT") or REPO.parent)
    found = (
        importlib.util.find_spec("ysocial_federation") is not None
        or (root / "YFederation" / "ysocial_federation").is_dir()
    )
    if not found:
        return (
            "[preflight] optional for G11, required for a passing G11: ysocial_federation is missing (installed, or in "
            "YFORUM_REF_ROOT/YFederation); without it the federation tests and the World Simulation run are SKIPPED and "
            "the gate says so"
        )
    parts = ["[preflight] G11: the federation SDK is there"]
    if not (root / "YSimulator" / "run_server.py").exists():
        parts.append("but the checkout of YSimulator is not (the World Simulation run is SKIPPED)")
    elif importlib.util.find_spec("redis") is None:
        parts.append(
            "YSimulator needs the module redis for the World Simulation run (pip install redis)"
        )
    else:
        parts.append("and so are YSimulator and redis: the World Simulation run executes")
    return ", ".join(parts)


def main(argv=None) -> int:
    gate = (argv or sys.argv[1:] or ["G6"])[0]
    problems = []
    if sys.version_info < (3, 10):
        problems.append(f"Python {sys.version.split()[0]} is too old: 3.10 or newer is needed")
    absent = missing_modules(BASE if gate in ("G1", "G2") else FULL)
    if absent:
        problems.append("modules missing in this environment: " + ", ".join(absent))
    url, model = os.environ.get("YF_G6_LLM_URL", ""), os.environ.get("YF_G6_LLM_MODEL", "")
    if gate == "G6" and (url or model):
        if not (url and model):
            problems.append("YF_G6_LLM_URL and YF_G6_LLM_MODEL go together: set both or neither")
        else:
            reason = check_endpoint(url, model)
            if reason:
                problems.append(reason)
    optional = missing_modules({m: m for m in OPTIONAL.get(gate, {})})
    for item in optional:
        name = item.split(" ")[0]
        print(
            f"[preflight] optional for {gate}, required for a passing {gate}: {name} is missing: "
            f"{OPTIONAL[gate][name]}; without it that check is SKIPPED and the gate stays open"
        )
    if gate == "G9":
        embed_url = os.environ.get("YF_G9_LLM_URL", "http://127.0.0.1:11434")
        embed_model = os.environ.get("YF_G9_EMBED_MODEL", "embeddinggemma")
        reason = check_ollama_embeddings(embed_url, embed_model)
        if reason:
            print(
                f"[preflight] optional for G9, required for a passing G9: {reason}; without it the recall "
                "comparison of Italian against English with the real model is SKIPPED and the gate stays open. "
                f"On a machine that has it: ollama pull {embed_model}; YF_G9_LLM_URL=<url> scripts/run_gate_tests.sh G9"
            )
        else:
            print(
                f"[preflight] G9: Ollama at {embed_url} has {embed_model}: the real recall comparison runs"
            )
    if gate == "G11":
        print(sdk_message())
    refs = reference_checks()
    for line in refs["lines"]:
        print(f"[preflight] reference {line}")
    if refs["problems"]:
        if os.environ.get("YF_ALLOW_REF_MISMATCH") == "1":
            print(
                "[preflight] YF_ALLOW_REF_MISMATCH=1: the mismatch above is only a warning; those checks compare with other code"
            )
        else:
            problems.extend(refs["problems"])
            problems.append(
                "the reference checkouts must be the frozen ones (D-2, docs/parity/frozen_references.json); "
                "check them out, or set YF_ALLOW_REF_MISMATCH=1 to run anyway (the gate then does not compare with the frozen code)"
            )
    commit, changed = git_state()
    print(
        f"[preflight] {gate}: python {sys.version.split()[0]} at {sys.executable}; commit {commit}; "
        f"{len(changed)} tracked file(s) changed"
        + (": " + ", ".join(c[3:] for c in changed[:8]) if changed else "")
    )
    if problems:
        print("\nPREFLIGHT FAILED, nothing was run and no report was written.", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nUse PYTHON=/path/to/python of an environment made with:\n"
            "    python -m venv ~/.venvs/yforum && . ~/.venvs/yforum/bin/activate   # or: conda create -n yforum python=3.11\n"
            "    pip install -r requirements-dev.txt -r requirements-reference.txt\n"
            "then:  PYTHON=$(which python) scripts/run_gate_tests.sh " + gate,
            file=sys.stderr,
        )
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
