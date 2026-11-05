"""Interests, topics, votes and churn against the reference server: the same requests, the same answers and rows (F8).

Same method as ``tests/test_opinion_differential.py``: the reference (through ``tools/ref_oracle_worker.py``) and YForum
(services over the converted database) receive the same requests, every answer is compared (ids mapped back to the
reference's integers), then the tables the routes wrote (``interests``, ``user_interest``, ``voting``, ``left_on`` of
``user_mgmt``).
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
    "/set_interests": ("interest_service", "set_interests"),
    "/get_topics": ("interest_service", "get_topics"),
    "/set_user_interests": ("interest_service", "set_user_interests"),
    "/get_user_interests": ("interest_service", "get_user_interests"),
    "/get_post_topics": ("interest_service", "get_post_topics"),
    "/get_post_topics_name": ("interest_service", "get_post_topics_name"),
    "/cast_preference": ("interest_service", "cast_preference"),
    "/churn": ("interest_service", "churn_agents"),
}
ID_FIELDS = {
    "user_id": "user_mgmt",
    "tid": "rounds",
    "round": "rounds",
    "round_id": "rounds",
    "left_on": "rounds",
    "content_id": "post",
    "post_id": "post",
}


def build_requests(dataset, rnd):
    users = [u["id"] for u in dataset.rows("user_mgmt") if not u["is_page"]]
    names = [i["interest"] for i in dataset.rows("interests")]
    iids = [i["iid"] for i in dataset.rows("interests")]
    rounds = sorted(r["id"] for r in dataset.rows("rounds"))
    posts = [p["id"] for p in dataset.rows("post")]
    out = []

    def add(path, body, tag):
        method = {
            "/get_user_interests": "GET",
            "/get_post_topics": "GET",
            "/get_post_topics_name": "GET",
            "/get_topics": "GET",
        }.get(path, "POST")
        out.append({"method": method, "path": path, "json": body, "tag": tag})

    add("/set_interests", ["extra one", "extra two", "extra one"], "set names")
    add("/set_interests", None, "set null")
    add("/get_topics", {}, "topics")
    for user in users[:20]:
        for round_id in rnd.sample(rounds[:20], 3):
            pool = rnd.sample(names, 2) + ["fresh " + str(rnd.randint(1, 4))] + rnd.sample(iids, 1)
            add(
                "/set_user_interests",
                {
                    "user_id": user,
                    "round": round_id,
                    "interests": rnd.sample(pool, rnd.randint(1, 3)),
                },
                "set user interests",
            )
    add("/set_user_interests", {"user_id": users[0], "interests": ["x"]}, "no round")
    add("/set_user_interests", {"user_id": users[0], "round": rounds[0]}, "no interests")
    for user in users[:20]:
        for window in (0, 3, 12):
            add(
                "/get_user_interests",
                {"user_id": user, "round_id": rounds[15], "time_window": window, "n_interests": 5},
                "get user interests",
            )
    add("/get_user_interests", {"user_id": users[0]}, "get no round")
    for post in rnd.sample(posts, 20):
        add("/get_post_topics", {"post_id": post}, "post topics")
        add("/get_post_topics_name", {"post_id": post}, "post topics name")
    for post in rnd.sample(posts, 20):
        for vote in ("up", "down", "R"):
            add(
                "/cast_preference",
                {
                    "user_id": rnd.choice(users),
                    "tid": rnd.choice(rounds),
                    "content_id": post,
                    "content_type": rnd.choice(["post", "comment"]),
                    "vote": vote,
                },
                "vote",
            )
    add(
        "/cast_preference",
        {"user_id": users[0], "tid": rounds[0], "content_type": "post", "vote": "up"},
        "vote no content",
    )
    add("/churn", {"user_id": users[3], "left_on": rounds[10]}, "churn one")
    add("/churn", {"user_id": users[3], "left_on": rounds[11]}, "churn same again")
    add("/churn", {"n_users": 3, "left_on": rounds[12]}, "churn batch")
    add("/churn", {"n_users": 3, "left_on": rounds[13]}, "churn batch again")
    add("/churn", {"left_on": rounds[13]}, "churn nothing")
    return out


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = reference_root()
    if not (root / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    work = tmp_path_factory.mktemp("interests")
    dataset = generate(60, seed=4, n_rounds=48)
    reference = ReferenceBackend(dataset, work)
    (work / "y").mkdir()
    yforum = YForumBackend(dataset, reference.database, work / "y")
    yforum.services = build_services(yforum.engine, ServiceConfig())
    requests = build_requests(dataset, random.Random(13))
    yield dataset, reference, yforum, requests, reference.run(requests)
    yforum.close()


def back(yforum, dataset):
    inverse = {}
    for table, key in (("user_mgmt", "id"), ("post", "id"), ("rounds", "id"), ("interests", "iid")):
        for row in dataset.rows(table):
            inverse[yforum.mapper(table, row[key])] = row[key]
    return inverse


def to_reference(value, inverse, new_ids):
    if isinstance(value, dict):
        return {
            str(to_reference(k, inverse, new_ids)): to_reference(v, inverse, new_ids)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [to_reference(v, inverse, new_ids) for v in value]
    if isinstance(value, str) and value in inverse:
        return inverse[value]
    if isinstance(value, str) and len(value) == 36 and value.count("-") == 4:
        return new_ids.setdefault(value, "new")
    return value


def to_yforum(yforum, request):
    body = request["json"]
    if not isinstance(body, dict):
        return body
    body = json.loads(json.dumps(body))
    for key, table in ID_FIELDS.items():
        if isinstance(body.get(key), int):
            body[key] = yforum.mapper(table, body[key])
    if isinstance(body.get("interests"), list):
        body["interests"] = [
            yforum.mapper("interests", x) if isinstance(x, int) else x for x in body["interests"]
        ]
    return body


def test_every_route_answers_as_the_reference(world):
    dataset, _reference, yforum, requests, answers = world
    inverse = back(yforum, dataset)
    problems = []
    for request, ref in zip(requests, answers):
        service, method = ROUTES[request["path"]]
        try:
            status, body = 200, getattr(getattr(yforum.services, service), method)(
                to_yforum(yforum, request)
            )
        except InvalidRequest as exc:
            status, body = exc.status, None
        except Exception:
            status, body = 500, None
        tag = f"{request['path']} [{request['tag']}] {json.dumps(request['json'])[:100]}"
        if ref["status"] >= 500:
            if status < 500:
                problems.append(f"{tag}: reference {ref['status']}, YForum {status}")
            continue
        if status != ref["status"]:
            problems.append(f"{tag}: status {ref['status']} vs {status}")
            continue
        got = to_reference(body, inverse, {})
        want = ref["body"]
        if (
            request["path"] == "/get_topics"
        ):  # ids of the interests created by the test are new on both sides
            known = len(dataset.rows("interests"))
            want = [dict(t, id=t["id"] if t["id"] <= known else "new") for t in want]
        if request["path"] == "/get_user_interests":
            known = len(dataset.rows("interests"))
            want = [dict(t, id=t["id"] if t["id"] <= known else "new") for t in want]
            got = [dict(t) for t in got]
        if request["path"] in ("/get_post_topics",):
            got, want = sorted(map(str, got)), sorted(map(str, want))
        if got != want:
            problems.append(f"{tag}: reference {want} YForum {got}")
    assert len(requests) > 150
    assert not problems, "\n".join(problems[:12])


def _yf(yforum, sql):
    from sqlalchemy import text

    with yforum.engine.connect() as con:
        return [tuple(r) for r in con.execute(text(sql)).fetchall()]


def test_the_rows_written_are_the_same(world):
    _dataset, reference, yforum, _requests, _answers = world
    ref = sqlite3.connect(reference.database)

    def rows(con_rows):
        return sorted(con_rows, key=repr)

    cases = {
        "interests": "select interest from interests",
        "user_interest": (
            "select i.interest from user_interest u join interests i on i.iid = u.interest_id"
        ),
        "voting": "select preference, content_type from voting",
        "left": "select count(*) from user_mgmt where left_on is not null",
    }
    for name, sql in cases.items():
        assert rows(tuple(r) for r in ref.execute(sql).fetchall()) == rows(_yf(yforum, sql)), name
