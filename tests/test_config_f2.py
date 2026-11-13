"""F2: forum keys of the configuration, the translation of the reference files and the messages of the validator."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import reference_root
from YForum.cli.validate import validate_folder
from YForum.config_validation import ConfigError, load_schema, validate
from YForum.YServer.server import ForumServerCore

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import translate_config as tc  # noqa: E402

pytestmark = pytest.mark.unit

EXP = {
    "name": "small",
    "host": "0.0.0.0",
    "port": 5010,
    "debug": "True",
    "reset_db": "True",
    "modules": ["news", "voting"],
    "perspective_api": None,
}


def _reference_config():
    path = reference_root() / "YClientReddit" / "config_files" / "config.json"
    if not path.is_file():
        pytest.skip("YClientReddit is not checked out (set YFORUM_REF_ROOT)")
    return json.loads(path.read_text(encoding="utf-8"))


def test_schema_files_have_the_f2_names():
    assert (REPO / "schemas" / "config" / "server_config.schema.json").is_file()
    assert (REPO / "schemas" / "config" / "client_config.schema.json").is_file()
    assert not (REPO / "schemas" / "config" / "server_config.json").exists()
    assert load_schema("config/server_config")["$id"].endswith("server_config.schema.json")


def test_forum_keys_have_defaults():
    server = validate({}, "config/server_config")
    assert server["reset_db"] is False and server["modules"] == [
        "news",
        "voting",
        "image",
        "image_post",
    ]
    assert server["perspective_api"] is None and server["redis"]["enabled"] is False
    client = validate({}, "config/client_config")
    assert client["agents"]["age"] == {"min": 18, "max": 60}
    assert client["simulation"]["hourly_activity"]["14"] == 0.03
    assert (
        client["servers"]["llm_temperature"] == 0.6 and client["posts"]["visibility_rounds"] == 36
    )


@pytest.mark.parametrize(
    "document, schema, expected",
    [
        ({"agents": {"age": {"min": "old"}}}, "config/client_config", "agents/age/min:"),
        ({"agents": {"bogus": 1}}, "config/client_config", "agents/bogus: unknown key"),
        ({"simulation": {"slots": 24}}, "config/client_config", "simulation/slots: unknown key"),
        ({"bogus": 1}, "config/server_config", "bogus: unknown key"),
        ({"redis": {"port": 0}}, "config/server_config", "redis/port:"),
        ({"modules": ["news", "chess"]}, "config/server_config", "modules/1:"),
        (
            {"simulation": {"hourly_activity": {"x": 0.1}}},
            "config/client_config",
            "simulation/hourly_activity",
        ),
    ],
)
def test_errors_name_the_path_of_the_key(document, schema, expected):
    with pytest.raises(ConfigError) as caught:
        validate(document, schema)
    assert any(p.startswith(expected) for p in caught.value.problems), caught.value.problems


def test_validate_cli_prints_the_path_of_the_key(tmp_path):
    (tmp_path / "server_config.json").write_text(
        json.dumps({"redis": {"port": "x"}, "reset_db": "True"})
    )
    run = subprocess.run(
        [sys.executable, "-m", "YForum.cli.validate", "--config", str(tmp_path)],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 2
    assert "[server_config] redis/port:" in run.stdout and "[server_config] reset_db:" in run.stdout
    assert validate_folder(tmp_path)["valid"] is False


# ----------------------------------------------------------------------------------- translation


def test_every_schema_key_is_mapped_or_new_and_the_table_is_current():
    assert tc.uncovered_schema_keys() == []
    assert (REPO / "tests" / "parity" / "config-translation.md").read_text(
        encoding="utf-8"
    ) == tc.markdown()


def test_server_translation():
    result = tc.translate(exp=EXP)
    server = validate(result["server"], "config/server_config")
    assert server["experiment_name"] == "small" and server["reset_db"] is True
    assert server["modules"] == ["news", "voting"]
    dropped = {path for _, path, status, *_ in result["report"] if status == "dropped"}
    assert dropped == {"host", "port", "debug"} and result["unknown"] == []


@pytest.mark.parametrize(
    "value, expected", [("True", True), ("False", False), (True, True), (False, False)]
)
def test_reset_db_strings_become_booleans(value, expected):
    assert tc.translate(exp={"reset_db": value})["server"]["reset_db"] is expected


def test_reset_db_must_be_true_or_false():
    with pytest.raises(ValueError):
        tc.translate(exp={"reset_db": "maybe"})


def test_an_unknown_key_is_reported_not_dropped_silently():
    result = tc.translate(exp={"name": "x", "colour": "red"}, cfg={"mood": 1})
    assert result["unknown"] == ["exp:colour", "cfg:mood"]
    # a key inside a mapped section is carried over and then refused, with its path, by the schema
    inside = tc.translate(cfg={"agents": {"mood": 1}})
    with pytest.raises(ConfigError, match="agents/mood: unknown key"):
        validate(inside["client"], "config/client_config")


def test_reference_client_config_translates_to_the_schema_defaults(tmp_path):
    cfg = _reference_config()
    result = tc.translate(exp=EXP, cfg=cfg)
    assert result["unknown"] == []
    written = tc.write_documents(result, tmp_path)
    client = json.loads(written["client"].read_text())
    server = json.loads(written["server"].read_text())
    assert client["num_days"] == cfg["simulation"]["days"] == 30
    assert client["num_slots_per_day"] == server["simulation"]["num_slots_per_day"] == 24
    assert "servers.api" in {p for _, p, s, *_ in result["report"] if s == "dropped"}
    # F5 adds two follow probabilities that the reference configuration file does not have; their default is 0.0, the
    # value the reference agent has as a class attribute
    f5_defaults = ("probability_of_secondary_follow", "probability_of_follow_back")
    # F6 adds the agent parameters the reference reads with ``agents_cfg.get(name, default)``; the schema default is
    # that default
    f6_defaults = (
        "thread_browse_mode",
        "thread_browse_order",
        "thread_browse_max_nodes",
        "thread_browse_chunk_size",
        "thread_browse_top_k",
        "thread_browse_max_llm_steps",
        "thread_browse_snippet_chars",
        "thread_browse_context_window",
        "max_thread_context_chars",
        "max_replies_per_round",
        "reply_cooldown_rounds",
        "max_reply_chain_depth",
        "max_absolute_reply_depth",
        "max_comments_per_thread",
        "mention_decision_mode",
    )
    client["agents"] = {
        k: v
        for k, v in client["agents"].items()
        if not (k not in cfg["agents"] and ((k in f5_defaults and v == 0.0) or k in f6_defaults))
    }
    for section in ("agents", "posts"):
        assert client[section] == cfg[section], section
    assert client["servers"] == {k: v for k, v in cfg["servers"].items() if k != "api"}
    expected_sim = {
        k: v for k, v in cfg["simulation"].items() if k not in ("client", "days", "slots")
    }
    assert {k: client["simulation"][k] for k in expected_sim} == expected_sim
    assert validate_folder(tmp_path, "client_config.json")["valid"] is True


def test_every_key_of_the_reference_config_is_classified():
    cfg = _reference_config()
    for path in tc.flatten(cfg):
        assert tc.find_rule("cfg", path) is not None, path


def test_main_writes_files_and_exit_codes(tmp_path, capsys):
    exp = tmp_path / "exp.json"
    exp.write_text(json.dumps(EXP))
    out = tmp_path / "out"
    assert tc.main(["--exp-config", str(exp), "--out", str(out)]) == 0
    assert json.loads((out / "server_config.json").read_text())["experiment_name"] == "small"
    exp.write_text(json.dumps({"surprise": 1}))
    assert tc.main(["--exp-config", str(exp)]) == 1


# ------------------------------------------------------------------------------------- wiring


def test_reset_db_clears_the_experiment_at_server_start(tmp_path):
    db = {"type": "sqlite", "sqlite": {"filename": "s.db"}}
    sim = {"seed": 1, "simulation": {"num_slots_per_day": 3}}
    first = ForumServerCore(db, str(tmp_path), 1, "srv", 60, sim)
    first.register_client("a", 1)
    first.submit_actions("a", [])
    assert first.slot == 2
    first.database.close()
    resumed = ForumServerCore(db, str(tmp_path), 1, "srv", 60, sim)
    assert resumed.slot == 2  # reset_db false: the run resumes
    resumed.database.close()
    fresh = ForumServerCore(db, str(tmp_path), 1, "srv", 60, {**sim, "reset_db": True})
    assert (fresh.day, fresh.slot) == (1, 1)
    fresh.database.close()


def test_run_server_passes_the_forum_keys_on():
    import run_server

    config = validate({"reset_db": True, "redis": {"enabled": True}}, "config/server_config")
    passed = run_server.build_server_simulation_config(config)
    assert passed["reset_db"] is True and passed["redis"]["enabled"] is True
    assert passed["modules"] == ["news", "voting", "image", "image_post"]
