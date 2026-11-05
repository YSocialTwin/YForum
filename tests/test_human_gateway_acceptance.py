"""F11 acceptance of docs/human-gateway.md: what the document promises is what the gateway does.

Port of the acceptance of ``YServerReddit/docs/human-gateway.md`` (H5b). The offline half runs the real command
(``run_offline_gateway.py``) against an experiment folder, the online half the real HTTP server; the document is read, so a
change to it that the code does not follow (or the other way round) fails here."""

import json
import logging
import re
import subprocess
import sys
import urllib.error
import urllib.request

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from tests.conftest import REPO_ROOT
from tests.support.federation_host import Forum
from YForum.config_validation import load_config
from YForum.utils.init_db import initialize_database
from YForum.YGateway import ForumHumanGateway, RateLimiter, serve
from YForum.YGateway.core import ACTION_FIELDS, ALLOWED_ACTIONS, MAX_ACTIONS_PER_REQUEST, MAX_TEXT
from YForum.YGateway.http import TOKEN_HEADER
from YForum.YGateway.offline import core_call
from YForum.YServer.classes.models import Post

pytestmark = pytest.mark.integration

DOC = (REPO_ROOT / "docs" / "human-gateway.md").read_text(encoding="utf-8")
ANN = {"username": "ann", "email": "ann@x.org"}


def test_the_document_lists_exactly_the_actions_and_the_limits_of_the_code():
    documented = set(re.findall(r'^- `\{"action": "([a-z" |]+)"', DOC, flags=re.M))
    names = set()
    for item in documented:
        names |= set(re.findall(r"[a-z]+", item.replace('" | "', " ")))
    assert names == set(ALLOWED_ACTIONS)
    assert f"({MAX_TEXT} characters)" in DOC or f"{MAX_TEXT} characters" in DOC
    assert f"actions per request ({MAX_ACTIONS_PER_REQUEST})" in " ".join(DOC.split())
    for kind, fields in ACTION_FIELDS.items():
        for field in fields:
            assert f'"{field}"' in DOC or f"`{field}`" in DOC, (kind, field)
    for status in ("400", "401", "403", "404", "409", "429", "503"):
        assert status in DOC
    assert (
        TOKEN_HEADER in DOC
        and "human_gateway.lock" in DOC
        and "ray_ready.temp" in DOC
        and "human:" in DOC
    )


# -- offline: the command of the document ----------------------------------------------------------------------
@pytest.fixture()
def experiment(tmp_path):
    (tmp_path / "server_config.json").write_text(
        json.dumps({"server_name": "acc", "human": {"enabled": True}})
    )
    config = load_config(tmp_path / "server_config.json", "config/server_config")
    assert initialize_database(config["database"], tmp_path, logging.getLogger("acceptance"))
    return tmp_path


def offline(folder, op, body):
    run = subprocess.run(
        [sys.executable, "run_offline_gateway.py", str(folder)],
        cwd=REPO_ROOT,
        input=json.dumps({"op": op, "body": body}),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(
        run.stdout.strip().splitlines()[-1]
    )  # the answer is the last line of stdout, as the document says


def test_offline_register_state_and_act_as_documented(experiment):
    out = offline(experiment, "register", {"key": "3", "account": dict(ANN, language="it", age=31)})
    assert out["status"] == 200 and out["created"] is True
    uid = out["account_id"]
    assert (
        offline(experiment, "register", {"key": "3", "account": ANN})["created"] is False
    )  # idempotent
    state = offline(experiment, "state", ANN)
    assert (
        state["status"] == 200
        and state["account_id"] == uid
        and {"id", "day"} <= set(state["round"])
    )
    acts = [
        {"action": "post", "text": "hello from a person"},
        {"action": "post", "text": "no such place", "community": "nowhere"},
        {"action": "share", "post_id": "x"},
    ]
    out = offline(experiment, "act", dict(ANN, actions=acts))
    assert out["status"] == 200 and [r["ok"] for r in out["results"]] == [True, False, False]
    post_id = out["results"][0]["post_id"]
    out = offline(
        experiment,
        "act",
        dict(
            ANN,
            actions=[
                {"action": "comment", "post_id": post_id, "text": "c"},
                {"action": "react", "post_id": post_id, "type": "like"},
            ],
        ),
    )
    assert out["ok"] is True
    engine = create_engine(f"sqlite:///{experiment / 'database_server.db'}")
    with Session(engine) as s:
        assert {p.tweet for p in s.scalars(select(Post)).all()} == {"hello from a person", "c"}
    assert (experiment / "human_gateway.lock").exists()


def test_offline_answers_409_while_the_server_runs_and_400_on_bad_requests(experiment):
    (experiment / "ray_ready.temp").write_text("ns\n")
    assert offline(experiment, "state", ANN) == {
        "ok": False,
        "error": "the server is running",
        "status": 409,
    }
    (experiment / "ray_ready.temp").unlink()
    assert offline(experiment, "reset", {})["status"] == 409
    offline(experiment, "register", {"key": "3", "account": ANN})
    assert offline(experiment, "act", dict(ANN, actions=[]))["status"] == 400
    assert (
        offline(
            experiment,
            "act",
            {
                "username": "nobody",
                "email": "n@x.org",
                "actions": [{"action": "post", "text": "t"}],
            },
        )["status"]
        == 404
    )


def test_offline_refuses_everything_when_human_participation_is_disabled(tmp_path):
    (tmp_path / "server_config.json").write_text(json.dumps({"server_name": "acc"}))
    out = offline(tmp_path, "register", {"key": "1", "account": ANN})
    assert out["status"] == 403


def test_offline_never_resets_the_experiment_even_when_the_configuration_says_so(experiment):
    (experiment / "server_config.json").write_text(
        json.dumps({"server_name": "acc", "reset_db": True, "human": {"enabled": True}})
    )
    offline(experiment, "register", {"key": "3", "account": ANN})
    offline(experiment, "act", dict(ANN, actions=[{"action": "post", "text": "survives"}]))
    out = offline(
        experiment, "state", ANN
    )  # a second request would find nobody if the first had cleared the tables
    assert out["status"] == 200


# -- online: the HTTP gateway of the document --------------------------------------------------------------------
def test_the_http_gateway_answers_as_documented(tmp_path):
    forum = Forum(tmp_path, {"human": {"enabled": True}})
    token = "documented-token-123"
    server = serve(
        ForumHumanGateway(core_call(forum.server), RateLimiter(5, 0.0001)), token, "127.0.0.1", 0
    )
    port = server.server_address[1]

    def request(method, path, body=None, headers=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            method=method,
            headers={TOKEN_HEADER: token, **(headers or {})},
            data=None if body is None else json.dumps(body).encode(),
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")

    try:
        assert request("GET", "/v1/health") == (200, {"ok": True})
        assert request("GET", "/v1/health", headers={TOKEN_HEADER: "wrong"})[0] == 401
        status, out = request("POST", "/v1/register", {"key": "42", "account": ANN})
        assert status == 200 and out["created"] is True
        assert (
            request(
                "POST",
                "/v1/register",
                {"key": "43", "account": {"username": "u1", "email": "u1@x.org"}},
            )[0]
            == 409
        )
        assert request("POST", "/v1/state", ANN)[1]["round"]["id"] == forum.server.current_round_id
        assert request("POST", "/v1/state", {"username": "u1", "email": "u1@x.org"})[0] == 403
        assert request("POST", "/v1/state", {"username": "zz", "email": "zz@x.org"})[0] == 404
        post = {"action": "post", "text": "t"}
        assert request("POST", "/v1/act", dict(ANN, actions=[post] * 5))[0] == 200
        assert request("POST", "/v1/act", dict(ANN, actions=[post]))[0] == 429
    finally:
        server.shutdown()


def test_the_identity_of_a_person_in_the_federation_is_human_and_the_id_of_the_user_of_yweb(
    tmp_path,
):
    from tests.support import federation_sdk

    federation_sdk.require()
    from YForum.YServer.federation.adapter import YForumAdapter

    forum = Forum(tmp_path, {"human": {"enabled": True}})
    adapter = YForumAdapter("forum", 1, host=forum.server, accounts=forum.accounts)
    forum.server._federation_adapter = adapter
    gw = ForumHumanGateway(core_call(forum.server))
    uid = gw.register("yweb-17", ANN)[1]["account_id"]
    assert adapter.agent_of(uid) == "human:yweb-17"
