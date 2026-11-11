#!/usr/bin/env python3
"""Translate the configuration of the reference into YForum's (F2).

    python tools/translate_config.py --exp-config exp_config.json --config config.json --out DIR
    python tools/translate_config.py --doc tests/parity/config-translation.md

``exp_config.json`` of YServerReddit becomes ``server_config.json`` and ``config.json`` of YClientReddit becomes
``client_config.json`` (written to ``--out``, validated against ``schemas/config``). Every key of the reference is
classified in ``RULES`` below as

* ``mapped``   copied to a key of YForum (renamed or converted: the reason says how);
* ``dropped``  not carried over, with the reason (it configured something that does not exist in YForum);

and every key of the YForum schemas that has no reference counterpart is listed in ``NEW`` with the reason it exists.
A key of the input that no rule covers is an error (exit 1): the translation never loses a setting silently.
``--doc`` writes the full table as Markdown (``tests/parity/config-translation.md``).
"""

import argparse
import fnmatch
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from YForum.config_validation import ConfigError, load_schema, validate  # noqa: E402


def _bool(value: Any) -> bool:
    """``"True"`` / ``"False"`` strings of the reference (and real booleans) to a boolean."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ValueError(f"expected 'True' or 'False', got {value!r}")


# (file, reference key pattern, status, YForum key(s), conversion, reason)
# ``file``: "exp" = exp_config.json -> server_config.json, "cfg" = config.json -> client_config.json (and the server
# for ``slots``). A target ``=`` means the same path. Patterns use fnmatch on the dotted path.
Rule = Tuple[str, str, str, List[Tuple[str, str]], Optional[Callable], str]

RULES: List[Rule] = [
    ("exp", "name", "mapped", [("server", "experiment_name")], None, "name of the experiment"),
    (
        "exp",
        "host",
        "dropped",
        [],
        None,
        "bind address of the Flask server; YForum has no HTTP server, clients reach the server through Ray",
    ),
    (
        "exp",
        "port",
        "dropped",
        [],
        None,
        "HTTP port of the Flask server (server_config 'port' is the Ray client port, a different setting)",
    ),
    ("exp", "debug", "dropped", [], None, "Flask debug flag; logging is configured by 'logging'"),
    (
        "exp",
        "reset_db",
        "mapped",
        [("server", "reset_db")],
        _bool,
        "the string 'True'/'False' becomes a boolean; the reference default is 'True', YForum's is false (Q-14)",
    ),
    ("exp", "modules", "mapped", [("server", "modules")], None, "same list of optional modules"),
    ("exp", "perspective_api", "mapped", [("server", "perspective_api")], None, "same meaning"),
    (
        "cfg",
        "servers.api",
        "dropped",
        [],
        None,
        "URL of the Flask server; clients connect through the Ray address and namespace",
    ),
    (
        "cfg",
        "servers.*",
        "mapped",
        [("client", "=")],
        None,
        "LLM endpoints, same names and defaults",
    ),
    (
        "cfg",
        "simulation.client",
        "dropped",
        [],
        None,
        "name of the client class (YClientWithPages); YForum has a single client implementation",
    ),
    (
        "cfg",
        "simulation.days",
        "mapped",
        [("client", "num_days")],
        None,
        "days to simulate (F1 key of the client)",
    ),
    (
        "cfg",
        "simulation.slots",
        "mapped",
        [("client", "num_slots_per_day"), ("server", "simulation.num_slots_per_day")],
        None,
        "slots per day; the server and the client must agree (checked by the validator)",
    ),
    ("cfg", "simulation.*", "mapped", [("client", "=")], None, "same name, same default"),
    ("cfg", "agents.*", "mapped", [("client", "=")], None, "same name, same default"),
    ("cfg", "posts.*", "mapped", [("client", "=")], None, "same name, same default"),
]

# Keys of YForum with no counterpart in the reference: (file, key pattern, reason)
NEW: List[Tuple[str, str, str]] = [
    (
        "server",
        "server_name",
        "name of the orchestrator actor and prefix of its logs (the reference has one Flask app)",
    ),
    ("server", "namespace", "Ray namespace of the experiment (replaces the HTTP address)"),
    ("server", "address", "Ray cluster address"),
    ("server", "port", "Ray client port"),
    ("server", "min_to_start", "barrier of the clients (Ray coordination)"),
    ("server", "timeout_seconds", "heartbeat timeout of the clients"),
    (
        "server",
        "seed",
        "experiment seed: the UUID stream and every random stream derive from it (D-1)",
    ),
    (
        "server",
        "database.*",
        "database backend (SQLite or PostgreSQL); the reference takes it from environment/paths",
    ),
    ("server", "redis.*", "optional Redis, as in YSimulator"),
    (
        "server",
        "*_annotation",
        "annotation switches (F7): the reference reads them from the experiment file in wsgi.py (app.config) although its shipped exp_config.json does not list them; all false by default",
    ),
    (
        "server",
        "annotation_*",
        "annotation pool (F7): worker threads and bounded queue of the toxicity scoring; the reference scores inside the request",
    ),
    (
        "server",
        "stress_reward.*",
        "stress/reward switch of the server (F8): the reference reads stress_reward.enabled from the experiment file (or app.config); off by default",
    ),
    (
        "server",
        "share_enabled",
        "sharing of existing posts (F10): the reference reads share_enabled from app.config (or the federation); off by default",
    ),
    ("server", "platform_type", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "database_uri", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "data_path", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "is_remote", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "experiment_configuration_confirmed", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "opinion_dynamics_enabled", "mirror (F12) of the opinion switch of the experiment page; the runtime reads simulation.opinion_dynamics.enabled of the client configuration"),
    ("server", "stress_reward_enabled", "mirror (F12) of stress_reward.enabled, which the runtime reads"),
    ("server", "memory.*", "mirror (F12) of the memory switch of the experiment page; the runtime reads agents.memory_enabled of the client configuration"),
    ("server", "memory_embeddings", "embedding provider of the memory service (F9): service, host and model, edited in the experiment page"),
    ("server", "topics", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "avatar_mode", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    ("server", "force_placeholder_avatars", "host metadata of YSocial (F12): written and read by the experiment pages of YWeb; the runtime ignores it"),
    (
        "server",
        "federation.*",
        "opt-in federation with other platforms (F11): the reference reads the federation section of the experiment file in wsgi.py (init_federation); off by default (INV-01)",
    ),
    (
        "server",
        "human.*",
        "human participants (F11): the reference has the gateway of H5b started by the web application with its own arguments; here the switch, the loopback gateway and the limits are in the server configuration; off by default",
    ),
    ("server", "logging.*", "log files of the server"),
    ("client", "client_name", "name of the client process (prefix of its logs)"),
    (
        "client",
        "stress_reward.*",
        "stress/reward settings of the agents (F8): the reference reads stress_reward (or simulation.stress_reward) in base_agent.py although its shipped configuration does not list it; off by default",
    ),
    (
        "client",
        "simulation.stress_reward.*",
        "same settings under simulation (F8), as the reference accepts them",
    ),
    (
        "client",
        "federation.*",
        "federation on the client (F11): the reference reads the federation section of the client configuration in federation.install; off by default (INV-01)",
    ),
    (
        "client",
        "communities.*",
        "opt-in community actions of the agents (creation of thematic communities, cross-post): the reference reads the same section in YClientReddit y_client/communities.py; off by default",
    ),
    (
        "client",
        "llm.*",
        "language-model backend of the client (F6): compat or stub, prompts file and language, call recording; the reference reads the servers section and its own prompt files",
    ),
    (
        "client",
        "news.*",
        "news and images (F10): the feeds file, the URL list and the image feeds that fill the content store; the reference takes them from command-line arguments and from the experiment folder",
    ),
    ("client", "heartbeat_interval", "seconds between heartbeats (Ray coordination)"),
    ("client", "poll_interval", "seconds between polls when the server answers WAIT"),
    ("client", "seed", "client seed combined with the experiment seed"),
    ("client", "namespace", "Ray namespace of the server to join"),
    ("client", "ray_address", "Ray address of the cluster to join"),
    ("client", "logging.*", "log files of the client"),
    ("client", "mode", "what the client runs: empty cycle (F1) or rule-based agents (F5)"),
    (
        "client",
        "owner",
        "owner recorded on the agents (the reference takes it from the command line)",
    ),
    (
        "client",
        "population.*",
        "population, network and roster files (the reference takes them from the command line or the experiment folder)",
    ),
    (
        "client",
        "recsys.*",
        "recommenders of the agents without their own (the reference takes them from y_client.py arguments)",
    ),
]


def flatten(value: Any, prefix: str = "") -> Dict[str, Any]:
    """Dotted path -> leaf value; lists and null are leaves."""
    out: Dict[str, Any] = {}
    if isinstance(value, dict) and value:
        for key, sub in value.items():
            out.update(flatten(sub, f"{prefix}.{key}" if prefix else str(key)))
    else:
        out[prefix] = value
    return out


def set_path(target: Dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    for part in parts[:-1]:
        target = target.setdefault(part, {})
    target[parts[-1]] = value


def find_rule(file: str, path: str) -> Optional[Rule]:
    """The first rule of ``file`` whose pattern matches ``path`` (specific rules come before wildcards)."""
    for rule in RULES:
        if rule[0] == file and fnmatch.fnmatchcase(path, rule[1]):
            return rule
    return None


def translate(exp: Optional[dict] = None, cfg: Optional[dict] = None) -> Dict[str, Any]:
    """Translate the two reference documents.

    Returns ``{"server": {...}, "client": {...}, "report": [...], "unknown": [...]}``; the documents are not yet
    validated (``validate`` fills the defaults).
    """
    result: Dict[str, Any] = {"server": {}, "client": {}, "report": [], "unknown": []}
    for file, document in (("exp", exp), ("cfg", cfg)):
        if document is None:
            continue
        for path, value in flatten(document).items():
            rule = find_rule(file, path)
            if rule is None:
                result["unknown"].append(f"{file}:{path}")
                continue
            _, _, status, targets, convert, reason = rule
            if status == "dropped":
                result["report"].append((file, path, "dropped", None, reason))
                continue
            new_value = convert(value) if convert else value
            for document_name, target in targets:
                key = path if target == "=" else target
                set_path(result[document_name], key, new_value)
                result["report"].append((file, path, "mapped", f"{document_name}:{key}", reason))
    return result


def schema_leaves(name: str) -> List[str]:
    """Dotted paths of the keys of a schema; an object without declared properties (a free map) is a leaf."""
    found: List[str] = []

    def walk(node: Dict[str, Any], prefix: str) -> None:
        props = node.get("properties")
        if props:
            for key, sub in props.items():
                walk(sub, f"{prefix}.{key}" if prefix else key)
        else:
            found.append(prefix)

    walk(load_schema(name), "")
    return found


def uncovered_schema_keys() -> List[str]:
    """Keys of the YForum schemas that are neither the target of a rule nor listed in ``NEW``."""
    missing: List[str] = []
    for document, schema in (
        ("server", "config/server_config"),
        ("client", "config/client_config"),
    ):
        targets = [
            (t if t != "=" else None, rule[1])
            for rule in RULES
            for d, t in rule[3]
            if d == document
        ]
        for leaf in schema_leaves(schema):
            covered = any(
                fnmatch.fnmatchcase(leaf, f"{pattern}") if target is None else leaf == target
                for target, pattern in targets
            ) or any(f == document and fnmatch.fnmatchcase(leaf, pattern) for f, pattern, _ in NEW)
            if not covered:
                # a free map (hourly_activity, emotions) is covered by a rule on its entries
                covered = any(
                    target is None and fnmatch.fnmatchcase(leaf + ".x", pattern)
                    for target, pattern in targets
                )
            if not covered:
                missing.append(f"{document}:{leaf}")
    return missing


def write_documents(result: Dict[str, Any], out: Path) -> Dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = {}
    for name, schema in (("server", "config/server_config"), ("client", "config/client_config")):
        if not result[name]:
            continue
        data = validate(result[name], schema)
        path = out / f"{name}_config.json"
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        written[name] = path
    return written


def markdown() -> str:
    """The translation table as Markdown (``tests/parity/config-translation.md``)."""
    lines = [
        "# Translation of the reference configuration (F2)",
        "",
        "Generated by `tools/translate_config.py --doc`; every key of `exp_config.json` (YServerReddit) and `config.json`",
        "(YClientReddit) is mapped or dropped with a reason, every key of YForum without a counterpart is listed as new.",
        "",
        "## Reference keys",
        "",
        "| File | Key | Status | YForum key | Reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    names = {"exp": "exp_config.json", "cfg": "config.json"}
    for file, pattern, status, targets, _, reason in RULES:
        shown = ", ".join(
            f"{'server_config' if d == 'server' else 'client_config'}: `{pattern if t == '=' else t}`"
            for d, t in targets
        )
        lines.append(f"| {names[file]} | `{pattern}` | {status} | {shown or '-'} | {reason} |")
    lines += ["", "## New keys of YForum", "", "| File | Key | Reason |", "| --- | --- | --- |"]
    for file, pattern, reason in NEW:
        lines.append(f"| {file}_config.json | `{pattern}` | {reason} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--exp-config", type=Path, help="exp_config.json of YServerReddit")
    parser.add_argument("--config", type=Path, help="config.json of YClientReddit")
    parser.add_argument(
        "--out", type=Path, help="folder for server_config.json and client_config.json"
    )
    parser.add_argument("--doc", type=Path, help="write the translation table as Markdown")
    args = parser.parse_args(argv)
    if args.doc:
        args.doc.write_text(markdown(), encoding="utf-8")
        print(f"wrote {args.doc}")
        if not (args.exp_config or args.config):
            return 0
    if not (args.exp_config or args.config):
        parser.error("give --exp-config and/or --config (or --doc)")
    exp = json.loads(args.exp_config.read_text(encoding="utf-8")) if args.exp_config else None
    cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config else None
    result = translate(exp, cfg)
    for file, path, status, target, reason in result["report"]:
        print(f"{status:<8} {file}:{path} -> {target or '-'}  ({reason})")
    if result["unknown"]:
        for key in result["unknown"]:
            print(f"UNKNOWN  {key}: not covered by any rule", file=sys.stderr)
        return 1
    if args.out:
        try:
            for name, path in write_documents(result, args.out).items():
                print(f"wrote {path}")
        except ConfigError as exc:
            for problem in exc.problems:
                print(f"INVALID  {problem}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
