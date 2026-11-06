"""scripts/f5_run.py: a segment killed half way is undone from the snapshot taken before it."""

import importlib.util

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit


def load():
    spec = importlib.util.spec_from_file_location("f5_run", REPO_ROOT / "scripts" / "f5_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_restore_brings_back_the_files_of_the_snapshot(tmp_path):
    f5 = load()
    (tmp_path / "database_server.db").write_text("two days")
    (tmp_path / "agents_client_1.json").write_text("roster of two days")
    (tmp_path / "f5_state.json").write_text("{}")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "store.json").write_text("a")
    f5.snapshot(tmp_path)
    (tmp_path / "database_server.db").write_text("two days and half of the third")
    (tmp_path / "extra.tmp").write_text("left by the killed segment")
    (tmp_path / "content" / "store.json").write_text("b")
    f5.restore(tmp_path)
    assert (tmp_path / "database_server.db").read_text() == "two days"
    assert (tmp_path / "agents_client_1.json").read_text() == "roster of two days"
    assert (tmp_path / "content" / "store.json").read_text() == "a"
    assert not (tmp_path / "extra.tmp").exists()
    assert (tmp_path / "f5_state.json").exists()


def _reference_run(tmp_path, agents_section):
    import json

    (tmp_path / "client").mkdir()
    (tmp_path / "client" / "config.json").write_text(
        json.dumps({"simulation": {"days": 3, "slots": 24}, "agents": agents_section})
    )
    (tmp_path / "server_config.json").write_text(json.dumps({"name": "ref", "reset_db": "True"}))
    return tmp_path


def _client_args():
    import types

    client = {
        "client_name": "c1",
        "mode": "llm",
        "seed": 3,
        "logging": {},
        "llm": {"backend": "stub"},
        "agents": {"llm_agents": ["stubllm"]},
    }
    return client, types.SimpleNamespace(llm_backend="stub")


def test_reference_without_thread_browse_mode_runs_with_browsing_off(tmp_path, monkeypatch):
    monkeypatch.delenv("YF_AGENT_OVERRIDES", raising=False)
    client, args = _client_args()
    translated = load().translated_client(client, _reference_run(tmp_path, {}), 10, args)
    assert translated["agents"]["thread_browse_mode"] == "off"


def test_reference_with_thread_browse_mode_keeps_it(tmp_path, monkeypatch):
    monkeypatch.delenv("YF_AGENT_OVERRIDES", raising=False)
    client, args = _client_args()
    translated = load().translated_client(
        client, _reference_run(tmp_path, {"thread_browse_mode": "llm"}), 10, args
    )
    assert translated["agents"]["thread_browse_mode"] == "llm"
