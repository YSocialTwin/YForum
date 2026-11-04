# Provenance: adapted from YDating YDating/config_validation.py (commit 7279981).
# Changes: schema folder and docstring name YForum; otherwise identical
"""Validation of the configuration files against the JSON Schemas in ``schemas/``.

Every configuration key has a schema entry with a default and a description, so that the YSocial admin
can later generate forms from the schemas without gaps. ``load_config`` validates a file, fills the
defaults and returns the result; unknown or out-of-range keys are rejected with the path of the problem.
"""

import copy
import json
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft7Validator

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


class ConfigError(ValueError):
    """A configuration file does not satisfy its schema."""

    def __init__(self, problems: List[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def load_schema(name: str) -> Dict[str, Any]:
    """Load ``schemas/<name>.json`` (for example ``config/server_config``)."""
    with open(SCHEMA_DIR / f"{name}.json", "r", encoding="utf-8") as handle:
        return json.load(handle)


def apply_defaults(value: Any, schema: Dict[str, Any]) -> Any:
    """Return ``value`` with the defaults of ``schema`` filled in (objects are completed recursively)."""
    if schema.get("type") == "object" or "properties" in schema:
        result = dict(value) if isinstance(value, dict) else {}
        for key, sub in schema.get("properties", {}).items():
            if key in result:
                result[key] = apply_defaults(result[key], sub)
            elif "default" in sub:
                default = copy.deepcopy(sub["default"])
                result[key] = apply_defaults(default, sub) if isinstance(default, dict) else default
        return result
    return value


def _path(error) -> str:
    return "/".join(str(p) for p in error.absolute_path) or "<root>"


def validate(config: Any, schema_name: str) -> Dict[str, Any]:
    """Validate ``config`` against the named schema and return it with the defaults applied."""
    schema = load_schema(schema_name)
    validator = Draft7Validator(schema)
    problems = sorted(f"{_path(e)}: {e.message}" for e in validator.iter_errors(config))
    if problems:
        raise ConfigError(problems)
    return apply_defaults(config, schema)


def load_config(path, schema_name: str) -> Dict[str, Any]:
    """Read a JSON file, validate it against the named schema and apply the defaults."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ConfigError([f"{path}: invalid JSON ({exc})"]) from exc
    return validate(data, schema_name)
