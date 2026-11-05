"""Opinions, custom features and stress/reward against the reference server: the same requests, the same answers (F8).

The reference (YServerReddit, through ``tools/ref_oracle_worker.py`` with the stress/reward switch on) and YForum (the
services over the converted database) receive the same sequence of requests; each answer pair is compared (status and
body; a 5xx matches any 5xx, a 4xx must have the same status), then the tables the routes wrote are compared row by row.
Ids are mapped as in the other differential tests: users, posts, rounds and interests are UUIDs in YForum.
"""

import json
import random
import sqlite3

import pytest

from tests.support.differential import ReferenceBackend, YForumBackend, reference_root
from tests.support.synth_forum import generate
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.integration

ROUTES = {
    "/get_user_opinions": ("opinion_service", "get_user_opinions"),
    "/get_users_opinions": ("opinion_service", "get_users_opinions"),
    "/set_user_opinions": ("opinion_service", "set_user_opinions"),
    "/set_user_custom_features": ("opinion_service", "set_user_custom_features"),
    "/get_user_custom_features": ("opinion_service", "get_user_custom_features"),
    "/get_stress_reward": ("stress_reward_service", "get_stress_reward"),
    "/set_stress_reward_variations": ("stress_reward_service", "set_stress_reward_variations"),
}


def build_requests(dataset, rnd):
    users = [u["id"] for u in dataset.rows("user_mgmt") if not u["is_page"]]
    names = [i["interest"] for i in dataset.rows("interests")]
    rounds = sorted(r["id"] for r in dataset.rows("rounds"))
    out = []

    def add(path, body, tag):
        out.append({"method": "POST", "path": path, "json": body, "tag": tag})

    sample = users[:12]
    # opinions: by name, repeated in later rounds, the same round twice, stubborn topics, out-of-range and bad values
    for round_id in rounds[2:8]:
        for user in sample:
            topics = rnd.sample(names, rnd.randint(1, 3))
            add(
                "/set_user_opinions",
                {
                    "user_id": user,
                    "round": round_id,
                    "opinions": {t: round(rnd.random(), 4) for t in topics},
                    "id_interacted_with": rnd.choice([-1, rnd.choice(users)]),
                    "id_post": -1,
                    "stubborn_topics": rnd.choice([[], [topics[0]], {topics[0]: True}]),
                },
                "set",
            )
    add(
        "/set_user_opinions",
        {"user_id": sample[0], "round": rounds[3], "opinions": {names[0]: 0.9}},
        "dup",
    )
    add(
        "/set_user_opinions",
        {"user_id": sample[0], "round": rounds[3], "opinions": {"brand new topic": 0.3}},
        "new",
    )
    add(
        "/set_user_opinions",
        {"user_id": sample[0], "round": rounds[3], "opinions": {names[0]: "abc"}},
        "bad value",
    )
    add("/set_user_opinions", {"user_id": sample[0], "opinions": {names[0]: 0.2}}, "no round")
    add("/set_user_opinions", {"round": rounds[3], "opinions": {names[0]: 0.2}}, "no user")
    add("/set_user_opinions", {"user_id": sample[1], "round": rounds[9], "opinions": {}}, "empty")
    for user in users[:30]:
        add("/get_user_opinions", {"user_id": user}, "get")
    add("/get_user_opinions", {}, "get no user")
    for user in users[:30]:
        for topic in rnd.sample(names + ["nosuchtopic"], 3):
            add("/get_users_opinions", {"user_id": user, "topic": topic}, "get many")
    add("/get_users_opinions", {"user_id": users[0]}, "get many no topic")
    # custom features
    add(
        "/set_user_custom_features",
        {"user_id": sample[0], "custom_features": {"job": "nurse", " ": "x", "age": 41}},
        "cf dict",
    )
    add(
        "/set_user_custom_features",
        {
            "user_id": sample[1],
            "custom_features": [
                {"key": "hobby", "value": "chess"},
                {"key": "", "value": "no"},
                {"feature_type": "trait", "key": "calm", "value": None},
                "not a dict",
            ],
        },
        "cf list",
    )
    add(
        "/set_user_custom_features",
        {"user_id": sample[1], "custom_features": [{"key": "only", "value": 1}]},
        "cf replace",
    )
    add("/set_user_custom_features", {"user_id": sample[2], "custom_features": 5}, "cf junk")
    for user in sample[:4]:
        add("/get_user_custom_features", {"user_id": user}, "cf get")
    add("/get_user_custom_features", {}, "cf get no user")
    # stress/reward: variations in several rounds, a few invalid ones, then reads with different windows
    actions = ["reaction:like", "comment:hostile", "share:positive", None]
    for round_id in rounds[:10]:
        for user in sample[:6]:
            add(
                "/set_stress_reward_variations",
                {
                    "user_id": user,
                    "tid": round_id,
                    "action": rnd.choice(actions),
                    "variations": [
                        {"variable": "stress", "value": round(rnd.uniform(-0.2, 0.4), 4)},
                        {"variable": "Reward ", "value": round(rnd.uniform(-0.2, 0.4), 4)},
                        {"variable": "mood", "value": 0.1},
                        {"variable": "stress", "value": 7},
                        {"variable": "stress", "value": "x"},
                    ],
                },
                "variations",
            )
    add(
        "/set_stress_reward_variations",
        {
            "user_id": sample[0],
            "tid": rounds[2],
            "variable": "stress",
            "value": 0.25,
            "action": "x",
        },
        "single",
    )
    add(
        "/set_stress_reward_variations",
        {"user_id": sample[0], "variations": [], "tid": rounds[2]},
        "empty variations",
    )
    add("/set_stress_reward_variations", {"tid": rounds[2]}, "no user")
    for round_id in rounds[:14]:
        for user in sample[:6]:
            for backward in (24, 3, 0):
                add(
                    "/get_stress_reward",
                    {"user_id": user, "tid": round_id, "backward_rounds": backward},
                    f"stress b{backward}",
                )
    add("/get_stress_reward", {"agent_id": sample[0], "tid": rounds[5]}, "agent_id")
    add("/get_stress_reward", {"user_id": sample[0]}, "no tid")
    # variations after an aggregate exists: the aggregate is the anchor, later variations are added to it
    for user in sample[:3]:
        add(
            "/set_stress_reward_variations",
            {
                "user_id": user,
                "tid": rounds[7],
                "variations": [{"variable": "stress", "value": 0.3}],
            },
            "late",
        )
        add(
            "/get_stress_reward",
            {"user_id": user, "tid": rounds[8], "backward_rounds": 24},
            "after aggregate",
        )
        add(
            "/get_stress_reward",
            {"user_id": user, "tid": rounds[8], "backward_rounds": 24},
            "again",
        )
    return out


ID_FIELDS = {"user_id": "user_mgmt", "agent_id": "user_mgmt", "tid": "rounds", "round": "rounds"}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    import os

    root = reference_root()
    if not (root / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    work = tmp_path_factory.mktemp("opinions")
    os.environ["YF_ORACLE_APP_CONFIG"] = json.dumps({"stress_reward_enabled": True})
    dataset = generate(60, seed=3, n_rounds=48)
    reference = ReferenceBackend(dataset, work)
    (work / "y").mkdir()
    yforum = YForumBackend(dataset, reference.database, work / "y")
    yforum.services = build_services(yforum.engine, ServiceConfig(stress_reward_enabled=True))
    requests = build_requests(dataset, random.Random(8))
    answers = reference.run(requests)
    yield dataset, reference, yforum, requests, answers
    yforum.close()
    os.environ.pop("YF_ORACLE_APP_CONFIG", None)


def to_yforum(yforum, request):
    body = json.loads(json.dumps(request["json"]))
    mapper = yforum.mapper
    for key, table in ID_FIELDS.items():
        if isinstance(body.get(key), int):
            body[key] = mapper(table, body[key])
    if isinstance(body.get("id_interacted_with"), int) and body["id_interacted_with"] != -1:
        body["id_interacted_with"] = mapper("user_mgmt", body["id_interacted_with"])
    if isinstance(body.get("id_post"), int) and body["id_post"] != -1:
        body["id_post"] = mapper("post", body["id_post"])
    if request["path"] == "/set_user_opinions" and "id_interacted_with" in body:
        body["id_interacted_with"] = body["id_interacted_with"]
    return body


def call_yforum(yforum, request):
    service, method = ROUTES[request["path"]]
    try:
        return 200, getattr(getattr(yforum.services, service), method)(to_yforum(yforum, request))
    except InvalidRequest as exc:
        return exc.status, None
    except Exception:
        return 500, None


def test_every_route_answers_as_the_reference(world):
    dataset, _reference, yforum, requests, answers = world
    topic_of = {yforum.mapper("interests", i["iid"]): i["iid"] for i in dataset.rows("interests")}
    problems, compared = [], 0
    informative = {"many": 0, "stress": 0, "opinions": 0}
    for request, ref in zip(requests, answers):
        status, body = call_yforum(yforum, request)
        compared += 1
        tag = f"{request['path']} [{request['tag']}] {json.dumps(request['json'])[:120]}"
        if ref["status"] >= 500:
            if status < 500:
                problems.append(f"{tag}: reference {ref['status']}, YForum {status}")
            continue
        if ref["status"] != status:
            problems.append(f"{tag}: status {ref['status']} vs {status}")
            continue
        if ref["status"] >= 400:
            continue
        if request["path"] == "/get_user_opinions":
            known = set(topic_of.values())
            body = {k: [v[0], topic_of.get(v[1], "new")] for k, v in body.items()}
            ref["body"] = {
                k: [v[0], v[1] if v[1] in known else "new"] for k, v in ref["body"].items()
            }
        if request["path"] == "/get_users_opinions":
            body, ref_body = sorted(body), sorted(ref["body"])
        else:
            ref_body = ref["body"]
        if request["path"] == "/get_users_opinions" and ref_body:
            informative["many"] += 1
        if request["path"] == "/get_user_opinions" and ref_body:
            informative["opinions"] += 1
        if request["path"] == "/get_stress_reward":
            informative["stress"] += sum(1 for k in ("stress", "reward") if ref_body[k] > 0)
            for key in ("stress", "reward"):
                if abs(body[key] - ref_body[key]) > 1e-9:
                    problems.append(f"{tag}: {key} {ref_body[key]} vs {body[key]}")
            continue
        if body != ref_body:
            problems.append(f"{tag}: reference {ref_body} YForum {body}")
    assert compared > 400
    # the comparison must have looked at something: non-empty neighbour lists, opinions and non-zero stress values
    assert min(informative.values()) >= 10, informative
    assert not problems, "\n".join(problems[:12])


def _yf(yforum, sql):
    from sqlalchemy import text

    with yforum.engine.connect() as con:
        return sorted(tuple(r) for r in con.execute(text(sql)).fetchall())


def test_the_rows_written_are_the_same(world):
    dataset, reference, yforum, _requests, _answers = world
    ref = sqlite3.connect(reference.database)
    queries = {
        "opinions": (
            "select a.agent_id, a.tid, i.interest, round(a.opinion, 9), a.stubborn, a.id_interacted_with, a.id_post "
            "from agent_opinion a join interests i on i.iid = a.topic_id",
            "select a.agent_id, a.tid, i.interest, round(a.opinion, 9), a.stubborn, a.id_interacted_with, a.id_post "
            "from agent_opinion a join interests i on i.iid = a.topic_id",
        ),
        "features": (
            "select user_id, feature_type, key, value from agent_custom_features",
            "select user_id, feature_type, key, value from agent_custom_features",
        ),
        "stress": (
            "select uid, variable, round(value, 9), type, coalesce(action, ''), tid from stress_reward",
            "select uid, variable, round(value, 9), type, coalesce(action, ''), tid from stress_reward",
        ),
    }
    for name, (ref_sql, yf_sql) in queries.items():
        ref_rows = sorted(tuple(r) for r in ref.execute(ref_sql).fetchall())
        yf_rows = _yf(yforum, yf_sql)
        assert ref_rows, name
        assert len(ref_rows) == len(yf_rows), (name, len(ref_rows), len(yf_rows))
        # ids differ in form (integers and UUIDs): compare the values that do not carry ids, in sorted order
        keep = {
            "opinions": (2, 3, 4),
            "features": (1, 2, 3),
            "stress": (1, 2, 3, 4),
        }[name]
        pick = lambda rows: sorted(tuple(r[i] for i in keep) for r in rows)  # noqa: E731
        assert pick(ref_rows) == pick(yf_rows), name
