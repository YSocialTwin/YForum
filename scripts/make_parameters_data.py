#!/usr/bin/env python3
"""Write docs/assets/data/parameters.json (the data of the page "Parameters") from the JSON Schemas of the runtime.

``python scripts/make_parameters_data.py``           rewrite the file
``python scripts/make_parameters_data.py --check``   exit 1 when the file is not up to date

Settings, types, bounds, choices, defaults and the English descriptions come from ``schemas/config`` (the files the runtime
validates against). The Italian descriptions come from ``scripts/parameters_it.json`` (path -> text); a setting without one
shows the English text. Nothing else is written by hand, so the page cannot drift from the schemas.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "schemas" / "config"
OUTPUT = ROOT / "docs" / "assets" / "data" / "parameters.json"
ITALIAN = ROOT / "scripts" / "parameters_it.json"

#: settings that YSocial writes for its own use or that only matter to the web application
HOST = {
    "client_name",
    "namespace",
    "server_name",
    "address",
    "port",
    "ray_address",
    "database_uri",
    "data_path",
    "is_remote",
    "platform_type",
    "experiment_configuration_confirmed",
    "opinion_dynamics_enabled",
    "stress_reward_enabled",
    "avatar_mode",
    "force_placeholder_avatars",
    "owner",
    "simulation.num_slots_per_day",
    "database.sqlite.filename",
    "agents.memory_run_id",
    "agents.decision_logging_endpoint",
}

TITLES = {
    "run": ("Run and connection", "Esecuzione e connessione"),
    "database": ("Database", "Database"),
    "redis": ("Redis cache", "Cache Redis"),
    "logging": ("Logs", "Log"),
    "annotation": ("Annotations", "Annotazioni"),
    "human": ("Human participants", "Partecipanti umani"),
    "memory": ("Agent memory (server)", "Memoria degli agenti (server)"),
    "federation": ("Federation", "Federazione"),
    "servers": ("Language models", "Modelli linguistici"),
    "simulation": ("Population, time and actions", "Popolazione, tempo e azioni"),
    "opinion_dynamics": ("Opinion dynamics", "Dinamica delle opinioni"),
    "stress_reward": ("Stress and reward", "Stress e ricompensa"),
    "agents": ("Agents: profile and reading", "Agenti: profilo e lettura"),
    "agents.length": (
        "Agents: length and repetition of replies",
        "Agenti: lunghezza e ripetizione delle risposte",
    ),
    "agents.thread": (
        "Agents: thread browsing and replies",
        "Agenti: lettura dei thread e risposte",
    ),
    "agents.memory": ("Agents: memory and affect", "Agenti: memoria e affetto"),
    "posts": ("Posts", "Post"),
    "population": ("Population files", "File della popolazione"),
    "recsys": ("Recommenders", "Raccomandatori"),
    "llm": ("Language-model backend", "Backend del modello linguistico"),
    "news": ("News and images", "Notizie e immagini"),
    "communities": ("Communities", "Comunità"),
}

BASIC = {
    "mode",
    "min_to_start",
    "seed",
    "reset_db",
    "timeout_seconds",
    "database.type",
    "redis.enabled",
    "sentiment_annotation",
    "emotion_annotation",
    "toxicity_annotation",
    "annotation_workers",
    "human.enabled",
    "memory.enabled",
    "num_days",
    "servers.llm",
    "servers.llm_temperature",
    "simulation.starting_agents",
    "simulation.hourly_activity",
    "simulation.percentage_new_agents_iteration",
    "simulation.percentage_removed_agents_iteration",
    "simulation.opinion_dynamics.enabled",
    "simulation.opinion_dynamics.model_name",
    "simulation.opinion_dynamics.parameters.epsilon",
    "simulation.opinion_dynamics.parameters.mu",
    "simulation.emotion_annotation",
    "simulation.stress_reward.enabled",
    "agents.llm_agents",
    "agents.reading_from_follower_ratio",
    "agents.round_actions.min",
    "agents.round_actions.max",
    "agents.thread_browse_mode",
    "agents.memory_enabled",
    "agents.probability_of_follow_back",
    "agents.probability_of_secondary_follow",
    "recsys.content",
    "recsys.follow",
    "recsys.n_posts",
    "llm.backend",
    "llm.language",
    "llm.record_calls",
    "posts.visibility_rounds",
    "population.file",
    "news.feeds_file",
    "communities.creation.enabled",
}


def kind_of(node: dict) -> str:
    if "enum" in node:
        return "choice"
    t = node.get("type")
    t = [x for x in t if x != "null"][0] if isinstance(t, list) else t
    return {
        "integer": "int",
        "number": "float",
        "boolean": "bool",
        "string": "str",
        "array": "list",
        "object": "kv",
    }.get(t, "str")


def section_of(path: str) -> str:
    parts = path.split(".")
    if len(parts) == 1:
        if path in (
            "sentiment_annotation",
            "emotion_annotation",
            "toxicity_annotation",
            "annotation_workers",
            "annotation_queue",
            "perspective_api",
        ):
            return "annotation"
        return "run"
    if parts[0] == "agents":
        k = parts[1]
        if k.startswith("memory") or k.startswith("proactive_affect"):
            return "agents.memory"
        if (
            k.startswith("thread_browse")
            or k.startswith("max_")
            or k.startswith("reply_cooldown")
            or k.startswith("mention_decision")
            or k == "max_thread_context_chars"
        ):
            return "agents.thread"
        if k.startswith(("comment_", "post_", "reply_", "style_", "anti_", "forum_")):
            return "agents.length"
        return "agents"
    if parts[0] == "simulation" and parts[1] in ("opinion_dynamics", "stress_reward"):
        return parts[1]
    return parts[0]


def leaves(node: dict, prefix: str = ""):
    for key, sub in (node.get("properties") or {}).items():
        path = f"{prefix}.{key}" if prefix else key
        if path in HOST or path == "federation" or path.startswith("federation."):
            continue
        if sub.get("type") == "object" and sub.get("properties"):
            yield from leaves(sub, path)
        else:
            yield path, sub


def build_side(schema: dict, it: dict) -> list:
    groups: dict = {}
    for path, sub in leaves(schema):
        sid = section_of(path)
        label = path.split(".")[-1]
        groups.setdefault(sid, []).append(
            {
                "path": path,
                "kind": kind_of(sub),
                "default": sub.get("default"),
                "min": sub.get("minimum"),
                "xmin": sub.get("exclusiveMinimum"),
                "max": sub.get("maximum"),
                "choices": list(sub["enum"]) if "enum" in sub else None,
                "basic": path in BASIC,
                "label": label,
                "label_it": label,
                "help": sub.get("description", "")
                .replace("`", "")
                .replace(" or the federation", ""),
                "help_it": it.get(path, "").replace("`", ""),
            }
        )
    result = []
    for sid, fields in groups.items():
        title = TITLES.get(sid, (sid.replace("_", " ").capitalize(),) * 2)
        result.append({"id": sid, "title": title[0], "title_it": title[1], "fields": fields})
    result.sort(key=lambda s: (s["id"] != "run",))
    return result


def build() -> dict:
    it = json.loads(ITALIAN.read_text(encoding="utf-8")) if ITALIAN.is_file() else {}
    server = json.loads((SCHEMAS / "server_config.schema.json").read_text(encoding="utf-8"))
    client = json.loads((SCHEMAS / "client_config.schema.json").read_text(encoding="utf-8"))
    return {"server": build_side(server, it), "client": build_side(client, it)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = json.dumps(build(), indent=1, ensure_ascii=False, default=str) + "\n"
    if args.check:
        return 0 if OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == text else 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
