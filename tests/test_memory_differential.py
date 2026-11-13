"""The /memory/* routes and /log/agent_decision against the reference server: the same requests, the same answers (F9).

The reference (YServerReddit through ``tools/ref_oracle_worker.py``) and YForum (the services over the converted
database) receive the same sequence of requests: events (cold start, estimated importance, scaffold texts), cards,
digest, items, searches (with filters, aliases, windows), contexts and recent events. Each answer pair is compared (a 4xx
status must match, a 5xx matches any 5xx; bodies are equal once identifiers are normalised: users and posts through the
dataset mapping, generated ids by order of appearance). ``get_context`` with ``other_user_id`` is the reference defect
(always 500): YForum is run with ``memory_reference_get_context_500`` here, and the fix is checked on its own (DV-12).
The embedding backend is not configured on either side, so the lexical channel is what is compared.
"""

import json
import random
import re

import pytest
from sqlalchemy import text

from tests.support.differential import ReferenceBackend, YForumBackend, reference_root
from tests.support.synth_forum import generate
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.integration

ROUTES = {
    "/memory/reset": "reset",
    "/memory/event": "event",
    "/memory/social/upsert": "social_upsert",
    "/memory/thread/upsert": "thread_upsert",
    "/memory/community/get": "community_get",
    "/memory/community/update": "community_update",
    "/memory/item/upsert": "item_upsert",
    "/memory/search": "search",
    "/memory/get_context": "get_context",
    "/memory/events_recent": "events_recent",
    "/log/agent_decision": None,
}
USER_KEYS = {
    "actor_user_id",
    "target_user_id",
    "agent_user_id",
    "other_user_id",
    "last_thread_root_id",
}
POST_KEYS = {"thread_root_id", "target_post_id", "actor_post_id"}
GENERATED = {
    "event_id": "E",
    "memory_item_id": "I",
    "item_id": "I",
    "id": "I",
    "source_event_id": "E",
}
RUN = "diff-run"
TOPICS = ["climate", "economy", "dnd", "football", "music"]
TEXTS = [
    "we argued about climate policy and carbon taxes",
    "a long chat on dungeons and dragons campaigns",
    "someone praised the football match yesterday",
    "I disagree about the economy and inflation",
    "great music recommendation from a friend",
]


def build_requests(dataset, rnd):
    users = [u["id"] for u in dataset.rows("user_mgmt") if not u["is_page"]][:10]
    posts = [p["id"] for p in dataset.rows("post") if p["comment_to"] in (-1, None)][:8]
    out = []

    def add(path, body, tag):
        out.append({"method": "POST", "path": path, "json": body, "tag": tag})

    add("/memory/reset", {}, "reset no run")
    add("/memory/reset", {"run_id": RUN}, "reset")
    for round_id in range(1, 9):
        for actor in users[:4]:
            kind = rnd.choice(["comment", "post", "upvote", "downvote"])
            body = {
                "run_id": RUN,
                "round_id": round_id,
                "actor_user_id": actor,
                "event_type": kind,
                "target_user_id": rnd.choice(users),
                "thread_root_id": rnd.choice(posts),
                "target_post_id": rnd.choice(posts),
                "relation_label": rnd.choice([None, "hostile", "helpful", "Funny", "disagree"]),
                "tone_label": rnd.choice([None, "angry", "calm", "snarky"]),
                "topics": rnd.choice([None, rnd.sample(TOPICS, 2), json.dumps(["dnd"]), "climate"]),
                "salient_claim": rnd.choice(
                    [None, "carbon taxes are fair", "Memory tier A: x", ""]
                ),
                "cold_start_window": rnd.choice([2, 3, 5]),
                "weight": rnd.choice([1.0, 0.5, "x"]),
            }
            if rnd.random() < 0.7:
                body["event_text"] = rnd.choice(TEXTS)
            if rnd.random() < 0.4:
                body["importance"] = rnd.choice([0.2, 0.9, 1.7, -3, "abc"])
            body = {k: v for k, v in body.items() if v is not None}
            add("/memory/event", body, "event")
    add(
        "/memory/event",
        {"run_id": RUN, "round_id": 9, "actor_user_id": users[0], "event_type": "share"},
        "event bad type",
    )
    add(
        "/memory/event",
        {"run_id": RUN, "round_id": "x", "actor_user_id": users[0], "event_type": "post"},
        "event bad round",
    )
    add("/memory/event", {"run_id": RUN, "round_id": 9, "event_type": "post"}, "event no actor")
    add(
        "/memory/event",
        {"round_id": 9, "actor_user_id": users[0], "event_type": "post"},
        "event no run",
    )
    add(
        "/memory/event",
        {
            "run_id": RUN,
            "round_id": 9,
            "actor_user_id": users[0],
            "event_type": "post",
            "event_text": "memory pack",
        },
        "event scaffold text",
    )
    for i, user in enumerate(users[:5]):
        other = users[(i + 1) % 5]
        add(
            "/memory/social/upsert",
            {
                "run_id": RUN,
                "agent_user_id": user,
                "other_user_id": other,
                "affinity": 0.3 + i / 10,
                "conflict": "x",
                "trust": 0.5,
                "last_relation_label": "  Helpful ",
                "last_round_id": 3,
                "last_thread_root_id": posts[0],
                "event_count": 4,
                "summary_text": "they were friendly about " + TOPICS[i],
                "evidence_tail": rnd.choice(
                    [[{"salient_claim": "c1"}], "a note", None, "memory context"]
                ),
            },
            "social",
        )
        add(
            "/memory/thread/upsert",
            {
                "run_id": RUN,
                "agent_user_id": user,
                "thread_root_id": posts[i],
                "gist_text": "the thread is about " + TOPICS[i],
                "my_role": "Replier",
                "participants_top": [other],
                "entry_points": rnd.choice([["a"], "free text", None]),
                "last_seen_round_id": 5,
            },
            "thread",
        )
    add("/memory/social/upsert", {"run_id": RUN, "agent_user_id": users[0]}, "social no other")
    add("/memory/thread/upsert", {"run_id": RUN, "agent_user_id": users[0]}, "thread no root")
    add("/memory/community/get", {"run_id": RUN}, "digest before")
    add(
        "/memory/community/update",
        {
            "run_id": RUN,
            "round_id": 4,
            "digest_text": "a digest",
            "top_topics": ["climate"],
            "polarizing_issues": ["climate"],
            "norms": "be kind",
        },
        "digest",
    )
    add(
        "/memory/community/update",
        {"run_id": RUN, "round_id": 6, "memes": "memory pack", "norms": ["no spam"]},
        "digest scaffold",
    )
    add("/memory/community/get", {"run_id": RUN}, "digest after")
    add("/memory/community/get", {}, "digest no run")
    for kind in ("reflection", "summary", "event", "bogus"):
        add(
            "/memory/item/upsert",
            {
                "run_id": RUN,
                "agent_user_id": users[0],
                "item_type": kind,
                "text": f"a {kind} about climate and the economy",
                "round_id": 7,
                "importance": 0.8,
                "other_user_id": users[1],
                "thread_root_id": posts[0],
                "metadata": {
                    "evidence_tail": [{"salient_claim": "taxes"}],
                    "behavior_labels": ["x"],
                },
                "topic_tags": ["climate", "economy"],
            },
            "item " + kind,
        )
    add(
        "/memory/item/upsert",
        {"run_id": RUN, "agent_user_id": users[0], "item_type": "summary", "text": ""},
        "item no text",
    )
    add(
        "/memory/item/upsert",
        {"run_id": RUN, "agent_user_id": users[0], "item_type": "summary", "text": "memory tier B"},
        "item scaffold",
    )
    add(
        "/memory/item/upsert",
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "item_type": "summary",
            "text": "with an embedding",
            "embedding": [0.1, 0.2],
            "embedding_model": "m",
        },
        "item embedding",
    )
    queries = [
        "climate policy",
        "DnD campaign",
        "football match",
        "economy inflation",
        "music",
        "zzz unknown",
        "d&d",
    ]
    for user in users[:4]:
        for query in queries:
            add(
                "/memory/search",
                {
                    "run_id": RUN,
                    "agent_user_id": user,
                    "query_text": query,
                    "k": rnd.choice([3, 8, 100]),
                    "round_id": rnd.choice([None, 8, 20]),
                },
                "search",
            )
    add(
        "/memory/search",
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "query_text": "climate",
            "types": ["reflection"],
            "time_window_rounds": 3,
            "round_id": 8,
            "include_evidence_tail": True,
            "topic_tags": ["climate"],
            "max_chars": 300,
            "recency_half_life_rounds": 10,
        },
        "search filters",
    )
    add(
        "/memory/search",
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "query_text": "climate",
            "other_user_id": users[1],
            "thread_root_id": posts[0],
        },
        "search other",
    )
    add(
        "/memory/search",
        {"run_id": RUN, "agent_user_id": users[0], "query_text": " "},
        "search empty",
    )
    add("/memory/search", {"run_id": RUN, "query_text": "x"}, "search no agent")
    for user in users[:5]:
        add(
            "/memory/get_context",
            {"run_id": RUN, "agent_user_id": user, "thread_root_id": posts[0]},
            "context",
        )
        add(
            "/memory/get_context",
            {"run_id": RUN, "agent_user_id": user, "other_user_id": users[1]},
            "context other",
        )
    add("/memory/get_context", {"run_id": RUN}, "context no agent")
    add("/memory/events_recent", {"run_id": RUN}, "recent")
    add("/memory/events_recent", {"run_id": RUN, "limit": 5}, "recent 5")
    add("/memory/events_recent", {"run_id": RUN, "limit": -1}, "recent -1")
    add("/memory/events_recent", {}, "recent no run")
    add("/log/agent_decision", {"decision": "vote", "path": "/x", "tid": 3}, "log")
    add("/log/agent_decision", ["a"], "log list")
    add("/memory/reset", {"run_id": RUN}, "reset again")
    add("/memory/events_recent", {"run_id": RUN}, "recent after reset")
    return out


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = reference_root()
    if not (root / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    work = tmp_path_factory.mktemp("memory")
    dataset = generate(60, seed=3, n_rounds=48)
    reference = ReferenceBackend(dataset, work)
    (work / "y").mkdir()
    yforum = YForumBackend(dataset, reference.database, work / "y")
    config = ServiceConfig(memory_indexer=False, extra={"memory_reference_get_context_500": True})
    yforum.services = build_services(yforum.engine, config)
    requests = build_requests(dataset, random.Random(9))
    answers = reference.run(requests)
    yield dataset, reference, yforum, requests, answers
    yforum.close()


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class Normalizer:
    """Identifiers to comparable labels: dataset users and posts through the mapping, generated ids by appearance."""

    def __init__(self, yforum, dataset, yforum_side):
        self.side = yforum_side
        self.reverse = {}
        if yforum_side:
            for table in ("user_mgmt", "post"):
                for row in dataset.rows(table):
                    self.reverse[yforum.mapper(table, row["id"])] = f"{table}:{row['id']}"
        self.labels = {}

    def label(self, kind, value):
        key = (kind, value)
        if key not in self.labels:
            self.labels[key] = f"{kind}{len(self.labels)}"
        return self.labels[key]

    def text(self, value):
        if not self.side:
            return value
        return UUID.sub(lambda m: self.reverse.get(m.group(0), m.group(0)).split(":")[-1], value)

    def dataset_id(self, table, value):
        if value is None:
            return None
        if self.side:
            return self.reverse.get(value, f"?{value}")
        return f"{table}:{value}"

    def walk(self, node, key=None):
        if key == "user_map":
            return {
                self.dataset_id("user_mgmt", k if self.side else int(k)): v for k, v in node.items()
            }
        if isinstance(node, dict):
            return {k: self.walk(v, k) for k, v in node.items()}
        if isinstance(node, list):
            if key == "supporting_event_ids":
                return [self.label("E", v) for v in node]
            return [self.walk(v, key) for v in node]
        if key in GENERATED and node is not None and not isinstance(node, (float, bool)):
            return self.label(GENERATED[key], node)
        if key in USER_KEYS and node is not None:
            return self.dataset_id("user_mgmt", node)
        if key in POST_KEYS and node is not None:
            return self.dataset_id("post", node)
        if key == "user_map":
            return {
                self.dataset_id("user_mgmt", int(k) if not self.side else k): v
                for k, v in node.items()
            }
        if isinstance(node, str):
            return self.text(node)
        return node


def first_difference(a, b, path=""):
    """The first place two normalised answers differ, as a readable line."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if a.get(key) != b.get(key):
                return first_difference(a.get(key), b.get(key), f"{path}.{key}")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for index, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, f"{path}[{index}]")
    return f"{path}: reference {json.dumps(a)[:200]} vs YForum {json.dumps(b)[:200]}"


def to_yforum(yforum, request):
    body = json.loads(json.dumps(request["json"]))
    if not isinstance(body, dict):
        return body
    for key in USER_KEYS:
        if isinstance(body.get(key), int):
            body[key] = yforum.mapper("user_mgmt", body[key])
    for key in POST_KEYS:
        if isinstance(body.get(key), int):
            body[key] = yforum.mapper("post", body[key])
    return body


def call_yforum(yforum, request):
    name = ROUTES[request["path"]]
    try:
        if name is None:
            return 200, yforum.services.decision_log_service.log_agent_decision(request["json"])
        body = to_yforum(yforum, request)
        return 200, getattr(yforum.services.memory_service, name)(body)
    except InvalidRequest as exc:
        return exc.status, exc.body
    except Exception:
        return 500, None


def merge_pending(body):
    """The reference indexer marks items ``failed`` in the background: pending and failed are one count here."""
    meta = (body or {}).get("retrieval_meta") if isinstance(body, dict) else None
    if isinstance(meta, dict):
        summary = meta["embedding_status_summary"]
        summary["failed"] += summary.pop("pending")
        summary["pending"] = 0
    return body


def test_every_route_answers_as_the_reference(world):
    dataset, _reference, yforum, requests, answers = world
    ref_norm, yf_norm = Normalizer(yforum, dataset, False), Normalizer(yforum, dataset, True)
    problems, compared, informative = [], 0, {"search": 0, "context": 0, "events": 0}
    for request, ref in zip(requests, answers):
        status, body = call_yforum(yforum, request)
        compared += 1
        tag = f"{request['path']} [{request['tag']}] {json.dumps(request['json'])[:140]}"
        if ref["status"] >= 500:
            if status < 500:
                problems.append(f"{tag}: reference {ref['status']}, YForum {status}")
            continue
        if ref["status"] != status:
            problems.append(f"{tag}: status {ref['status']} vs {status} ({body})")
            continue
        ref_body = merge_pending(ref["body"])
        body = merge_pending(body)
        if request["path"] in ("/memory/search",) and ref["status"] == 200 and ref_body["items"]:
            informative["search"] += 1
        if (
            request["path"] == "/memory/get_context"
            and ref["status"] == 200
            and (ref_body["thread_card"] or ref_body["community_digest"])
        ):
            informative["context"] += 1
        if request["path"] == "/memory/events_recent" and ref_body and ref_body.get("events"):
            informative["events"] += 1
        a, b = ref_norm.walk(ref_body), yf_norm.walk(body)
        if request["path"] == "/memory/search" and ref["status"] == 200 and "items" not in a:
            problems.append(f"{tag}: shape {sorted(a)} vs {sorted(b)}")
            continue
        if request["path"] == "/memory/search" and ref["status"] == 200:
            for payload in (
                a,
                b,
            ):  # the score of a lexical match is a float: compared below with a tolerance
                payload["_scores"] = [i.pop("score") for i in payload["items"]]
                payload["_rel"] = [i.pop("relevance") for i in payload["items"]]
                payload["_imp"] = [i.pop("importance") for i in payload["items"]]
                payload["_rec"] = [i.pop("recency") for i in payload["items"]]
                payload.pop("memory_brief")
            for key in ("_scores", "_rel", "_imp", "_rec"):
                if a[key] != pytest.approx(b[key], abs=1e-9):
                    problems.append(f"{tag}: {key} {a[key]} vs {b[key]}")
            a.pop("_scores"), b.pop("_scores"), a.pop("_rel"), b.pop("_rel")
            a.pop("_imp"), b.pop("_imp"), a.pop("_rec"), b.pop("_rec")
            a["retrieval_meta"].pop("lexical_top_candidates", None)
            b["retrieval_meta"].pop("lexical_top_candidates", None)
        if a != b:
            problems.append(f"{tag}:\n  {first_difference(a, b)}")
    assert compared > 100
    assert min(informative.values()) >= 3, informative
    assert not problems, "\n".join(problems[:6])


def test_the_defect_of_get_context_with_other_user_is_fixed_by_default(world):
    dataset, _reference, yforum, _requests, _answers = world
    services = build_services(yforum.engine, ServiceConfig(memory_indexer=False))
    users = [u["id"] for u in dataset.rows("user_mgmt") if not u["is_page"]]
    body = {
        "run_id": RUN,
        "agent_user_id": yforum.mapper("user_mgmt", users[0]),
        "other_user_id": yforum.mapper("user_mgmt", users[1]),
    }
    out = services.memory_service.get_context(body)
    assert out["status"] == 200 and out["other_username"]


def test_the_rows_written_are_the_same(world):
    import sqlite3

    dataset, reference, yforum, _requests, _answers = world
    ref = sqlite3.connect(reference.database)
    queries = {
        "memory_interaction_events": "select run_id, round_id, event_type, relation_label, tone_label, topics_json, salient_claim, round(weight, 6), round(importance, 6), last_accessed_round, access_count from memory_interaction_events",
        "memory_social_cards": "select run_id, round(affinity, 6), round(conflict, 6), round(humor, 6), round(trust, 6), last_relation_label, last_round_id, event_count, summary_text, evidence_tail_json from memory_social_cards",
        "memory_thread_cards": "select run_id, gist_text, my_role, participants_top_json, entry_points_json, last_seen_round_id from memory_thread_cards",
        "memory_community_digests": "select run_id, round_id, digest_text, top_topics_json, norms_json, memes_json, polarizing_issues_json from memory_community_digests",
        "memory_items": "select run_id, item_type, round(importance, 6), round_id, recency_anchor_round, last_accessed_round, access_count, embedding_status = 'ready', topic_tags_json from memory_items where item_type != 'event' or text != ''",
    }
    for name, sql in queries.items():
        ref_rows = sorted(map(repr, ref.execute(sql).fetchall()))
        with yforum.engine.connect() as con:
            yf_rows = sorted(map(repr, (tuple(r) for r in con.execute(text(sql)).fetchall())))
        assert len(ref_rows) == len(yf_rows), (name, len(ref_rows), len(yf_rows))
        assert ref_rows == yf_rows, name
