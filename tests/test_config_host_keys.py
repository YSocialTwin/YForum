"""The server schema accepts the keys YSocial (YWeb) writes for its experiment pages (F12, Q-F12-1).

Host metadata and the mirrors of the experiment switches are optional, inert for the runtime and never filled in as
defaults; an unknown key is still refused.
"""

import pytest

from YForum.config_validation import ConfigError, validate

pytestmark = pytest.mark.unit

BASE = {
    "server_name": "orchestrator_server",
    "namespace": "forum_sim",
    "database": {"type": "sqlite", "sqlite": {"filename": "database_server.db"}},
}

HOST = {
    "platform_type": "forum",
    "database_uri": "experiments/x/database_server.db",
    "data_path": "experiments/x/",
    "is_remote": False,
    "experiment_configuration_confirmed": False,
    "opinion_dynamics_enabled": False,
    "stress_reward_enabled": False,
    "memory": {"enabled": False},
    "memory_embeddings": {
        "service": "ollama",
        "host": "http://127.0.0.1:11434",
        "model": "embeddinggemma",
    },
    "topics": ["politics"],
    "avatar_mode": "placeholder",
    "force_placeholder_avatars": True,
}


def test_the_host_keys_are_accepted_and_kept_as_written():
    result = validate({**BASE, **HOST}, "config/server_config")
    for key, value in HOST.items():
        assert result[key] == value


def test_without_them_none_is_filled_in():
    result = validate(dict(BASE), "config/server_config")
    assert not set(HOST) & set(result)


def test_an_unknown_key_is_still_refused():
    with pytest.raises(ConfigError, match="colour: unknown key"):
        validate({**BASE, "colour": "red"}, "config/server_config")


def test_the_memory_mirror_takes_no_other_key():
    with pytest.raises(ConfigError):
        validate({**BASE, "memory": {"enabled": True, "mode": "x"}}, "config/server_config")
