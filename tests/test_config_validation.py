"""Configuration files are validated against their JSON Schemas, with defaults filled in.

Ported from YDating/tests/test_config_validation.py.
"""

import json

import pytest

from tests.conftest import REPO_ROOT
from YForum.config_validation import ConfigError, load_config, load_schema, validate

pytestmark = pytest.mark.unit


def test_empty_server_config_gets_all_defaults():
    config = validate({}, "config/server_config")
    assert config["min_to_start"] == 1
    assert config["simulation"]["num_slots_per_day"] == 24
    assert config["database"]["type"] == "sqlite"
    assert config["database"]["sqlite"]["filename"] == "database_server.db"
    assert config["logging"]["enable_request_log"] is True
    assert config["namespace"] == "forum_sim"


def test_empty_client_config_gets_all_defaults():
    config = validate({}, "config/client_config")
    assert config["num_days"] == 1 and config["num_slots_per_day"] == 24
    assert config["namespace"] is None and config["ray_address"] is None
    assert config["logging"]["enable_execution_log"] is True


def test_unknown_key_is_rejected_with_its_path():
    with pytest.raises(ConfigError) as caught:
        validate({"simulation": {"slots": 3}}, "config/server_config")
    assert "simulation" in str(caught.value)
    with pytest.raises(ConfigError):
        validate({"bogus": 1}, "config/client_config")


def test_value_out_of_range_is_rejected():
    with pytest.raises(ConfigError):
        validate({"min_to_start": 0}, "config/server_config")
    with pytest.raises(ConfigError):
        validate({"num_days": -1}, "config/client_config")
    with pytest.raises(ConfigError):
        validate({"heartbeat_interval": 0}, "config/client_config")
    with pytest.raises(ConfigError):
        validate({"database": {"type": "mysql"}}, "config/server_config")


def test_invalid_json_is_reported_as_a_config_error(tmp_path):
    bad = tmp_path / "server_config.json"
    bad.write_text("{not json")
    with pytest.raises(ConfigError):
        load_config(bad, "config/server_config")


@pytest.mark.parametrize("schema", ["config/server_config", "config/client_config"])
def test_every_property_has_a_default_and_a_description(schema):
    """The admin will generate forms from the schemas: no property may lack either."""

    def walk(node, path):
        for key, sub in node.get("properties", {}).items():
            where = f"{path}/{key}"
            assert "description" in sub, f"{where} has no description"
            # ``x-no-default``: the key is read as "absent means off" (a key under ``simulation`` wins over the same
            # key at the top level, as in the reference), so a filled-in default would override the other one
            assert "default" in sub or sub.get("x-no-default"), f"{where} has no default"
            walk(sub, where)

    walk(load_schema(schema), schema)


@pytest.mark.parametrize("schema", ["config/server_config", "config/client_config"])
def test_schemas_are_valid_draft7_and_defaults_validate(schema):
    from jsonschema import Draft7Validator

    Draft7Validator.check_schema(load_schema(schema))
    validate(validate({}, schema), schema)  # the filled-in defaults satisfy the schema themselves


@pytest.mark.parametrize("name", ["server_config.json", "client_config.json"])
def test_example_configs_are_valid(name):
    schema = "config/" + name.removesuffix(".json")
    found = 0
    for folder in (REPO_ROOT / "example").iterdir():
        path = folder / name
        if path.exists():
            found += 1
            assert isinstance(load_config(path, schema), dict)
            json.loads(path.read_text())
    assert found >= 1
