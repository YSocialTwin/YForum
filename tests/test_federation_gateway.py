"""F11: the human participants of the forum (gateway logic, HTTP transport, offline) and their place in the federation.

Port of ``YServerReddit/tests/federation_gateway_impl.py`` (H5b). The reference runs the routes of a Flask application and
a person is checked through them; here the gateway reaches the methods of a ``ForumServerCore`` (no Flask, no Ray) and the
integer ids are UUIDs. The tests that need the federation SDK are skipped without it; the others run on any machine.
"""

import json
import urllib.request

import pytest
from sqlalchemy import select

from tests.support import federation_sdk
from tests.support.federation_host import Forum
from YForum.YGateway import ForumHumanGateway, RateLimiter, serve
from YForum.YGateway.http import TOKEN_HEADER
from YForum.YGateway.offline import core_call, handle_offline
from YForum.YServer.classes.models import Follow, Post, Post_topics, Reactions, User_mgmt

pytestmark = pytest.mark.unit

ANN = {"username": "ann", "email": "ann@x.org", "language": "it", "age": 30}
WHO = {"username": "ann", "email": "ann@x.org"}
HUMAN = {"human": {"enabled": True}}


@pytest.fixture()
def forum(tmp_path):
    return Forum(tmp_path, HUMAN)


@pytest.fixture()
def gw(forum):
    return ForumHumanGateway(core_call(forum.server), RateLimiter(burst=50, per_second=50))


def _register(gw, key="u1", account=ANN):
    status, out = gw.register(key, account)
    assert status == 200, out
    return out["account_id"]


def test_register_creates_a_person_once_and_refuses_the_username_of_an_agent(forum, gw):
    uid = _register(gw)
    with forum.session() as s:
        user = s.get(User_mgmt, uid)
        assert (user.user_type, user.username, user.language, user.age, user.owner) == (
            "human",
            "ann",
            "it",
            30,
            "human",
        )
    assert gw.register("u1", ANN) == (200, {"ok": True, "account_id": uid, "created": False})
    assert gw.register("u1", dict(ANN, username="u1", email="u1@x.org"))[0] == 409  # u1 is an agent
    assert gw.register("u1", dict(ANN, email="other@x.org"))[0] == 409  # the username is taken
    assert gw.register("", ANN)[0] == 400 and gw.register("k", {"username": "x"})[0] == 400
    assert gw.register("k", dict(ANN, username="x" * 16))[0] == 400
    assert gw.register("k", dict(ANN, username="y", email="y@x.org", age="30"))[0] == 400


def test_a_person_posts_comments_reacts_follows_and_reports_through_the_processors_of_the_server(
    forum, gw
):
    uid = _register(gw)
    forged = {
        "action": "post",
        "text": "My thread",
        "topics": ["forged"],
        "tid": "99",
        "user_id": forum.users[1],
        "emotions": ["joy"],
        "hashtags": ["#x"],
    }
    status, out = gw.act(WHO, [forged])
    assert status == 200 and out["ok"] is True
    with forum.session() as s:
        post = s.scalars(select(Post).where(Post.user_id == uid, Post.comment_to == "-1")).one()
        assert post.tweet == "My thread" and post.round == forum.server.current_round_id
        assert post.thread_id == post.id
    status, out = gw.act(
        WHO,
        [
            {"action": "comment", "post_id": post.id, "text": "a comment"},
            {"action": "react", "post_id": post.id, "type": "like"},
            {"action": "follow", "target": forum.users[2]},
            {"action": "report", "post_id": post.id, "type": "toxic"},
        ],
    )
    assert status == 200 and all(r["ok"] for r in out["results"]), out
    with forum.session() as s:
        assert (
            s.scalars(select(Post).where(Post.user_id == uid, Post.comment_to == post.id))
            .one()
            .tweet
            == "a comment"
        )
        assert s.scalars(select(Reactions).where(Reactions.user_id == uid)).one().type == "like"
        follow = s.scalars(select(Follow).where(Follow.user_id == uid)).one()
        assert (follow.follower_id, follow.action) == (forum.users[2], "follow")
    gw.act(WHO, [{"action": "unfollow", "target": forum.users[2]}])
    with forum.session() as s:
        rows = s.scalars(select(Follow).where(Follow.user_id == uid).order_by(Follow.seq)).all()
        assert [r.action for r in rows] == ["follow", "unfollow"]


@pytest.mark.parametrize(
    "action",
    [
        {"action": "share", "post_id": "p"},
        {"action": "post"},
        {"action": "post", "text": "x" * 4001},
        {"action": "react", "post_id": "p", "type": "love"},
        {"action": "comment", "text": "t"},
        {"action": "follow", "target": 2},
        {"action": "report", "post_id": "p", "type": "x"},
        {"action": "post", "text": "t", "crosspost_to": "forum"},
        {"action": "post", "text": "t", "community": ["x"]},
        "post",
    ],
)
def test_invalid_actions_are_refused_and_nothing_is_written(forum, gw, action):
    uid = _register(gw)
    status, out = gw.act(WHO, [action])
    assert status == 200 and out["ok"] is False and out["results"][0]["status"] == 400
    with forum.session() as s:
        assert s.scalars(select(Post).where(Post.user_id == uid)).first() is None


def test_only_persons_are_served_and_the_request_is_bounded(forum):
    g = ForumHumanGateway(core_call(forum.server), RateLimiter(burst=2, per_second=0.0001))
    assert (
        g.act({"username": "u1", "email": "u1@x.org"}, [{"action": "post", "text": "t"}])[0] == 403
    )
    assert (
        g.act({"username": "nobody", "email": "n@x.org"}, [{"action": "post", "text": "t"}])[0]
        == 404
    )
    assert g.act({"username": "ann"}, [])[0] == 400
    _register(g)
    assert g.act(WHO, [])[0] == 400 and g.act(WHO, [{"action": "post", "text": "t"}] * 21)[0] == 400
    pid = forum.post(1, "a post")
    react = {"action": "react", "post_id": pid, "type": "like"}
    assert g.act(WHO, [react] * 2)[0] == 200
    assert g.act(WHO, [react])[0] == 429
    assert g.state(WHO)[1]["round"]["id"] == forum.server.current_round_id


def test_a_server_that_is_down_is_a_503_not_a_crash(forum):
    def broken(method, *args):
        raise RuntimeError("actor died")

    g = ForumHumanGateway(broken)
    assert g.register("k", ANN)[0] == 503
    assert g.act(WHO, [{"action": "post", "text": "t"}])[0] == 503


def test_the_server_refuses_everything_unless_human_participation_is_enabled(tmp_path):
    forum = Forum(tmp_path)  # no human section: disabled
    g = ForumHumanGateway(core_call(forum.server))
    assert g.register("k", ANN)[0] == 403
    assert (
        forum.server.human_apply(
            forum.users[1], [{"action_type": "POST", "payload": {"tweet": "x"}}]
        )["status"]
        == 403
    )


def _http(port, token, op, body):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/{op}",
        data=json.dumps(body).encode() if not isinstance(body, bytes) else body,
        headers={TOKEN_HEADER: token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


def test_the_http_transport_needs_the_token_and_binds_a_loopback_address(gw):
    token = "t" * 20
    server = serve(gw, token, "127.0.0.1", 0, max_body=2048)
    try:
        port = server.server_address[1]
        assert _http(port, "nope", "register", {})[0] == 401
        assert _http(port, "", "state", {})[0] == 401
        status, out = _http(port, token, "register", {"key": "u1", "account": ANN})
        assert status == 200 and out["created"] is True
        status, out = _http(
            port, token, "act", dict(WHO, actions=[{"action": "post", "text": "over http"}])
        )
        assert status == 200 and out["ok"] is True
        assert _http(port, token, "state", WHO)[1]["username"] == "ann"
        assert _http(port, token, "act", b"not json")[0] == 400
        assert (
            _http(
                port, token, "act", dict(WHO, actions=[{"action": "post", "text": "x" * 3000}] * 2)
            )[0]
            == 400
        )  # body limit
        assert _http(port, token, "nowhere", {})[0] == 404
    finally:
        server.shutdown()
    with pytest.raises(ValueError):
        serve(gw, "short")
    with pytest.raises(ValueError):
        serve(gw, token, "0.0.0.0")
    with pytest.raises(ValueError):
        serve(gw, token, "192.168.1.5")


# -- the community of a thread ---------------------------------------------------------------------------
def test_a_person_can_choose_the_community_of_a_thread(forum, gw):
    """`community` is a topic of the forum, by name (any case) or id; unknown ones are refused; absent = as before."""
    uid = _register(gw)
    sport = forum.topics[1]
    status, out = gw.act(
        WHO,
        [
            {"action": "post", "text": "by name", "community": "SPORT"},
            {"action": "post", "text": "by id", "community": sport},
            {"action": "post", "text": "no community"},
            {"action": "post", "text": "unknown", "community": "nowhere"},
            {"action": "post", "text": "bad", "community": ["x"]},
        ],
    )
    assert status == 200 and [r["ok"] for r in out["results"]] == [
        True,
        True,
        True,
        False,
        False,
    ], out
    assert out["results"][3]["error"] == "unknown community"
    with forum.session() as s:
        posts = {
            p.tweet: p
            for p in s.scalars(
                select(Post).where(Post.user_id == uid, Post.comment_to == "-1")
            ).all()
        }
        topics = {
            t: [
                x.topic_id
                for x in s.scalars(select(Post_topics).where(Post_topics.post_id == p.id)).all()
            ]
            for t, p in posts.items()
        }
    assert topics == {"by name": [sport], "by id": [sport], "no community": []}


# -- federation ------------------------------------------------------------------------------------------
@pytest.fixture()
def fed(forum):
    federation_sdk.require()
    from YForum.YServer.federation import visibility
    from YForum.YServer.federation.adapter import YForumAdapter

    a = YForumAdapter(
        "forum", 1, host=forum.server, accounts=forum.accounts, crosspost_mode="agent_action"
    )
    forum.server._federation_adapter = a
    forum.server.services.config.extra["federation_adapter"] = a
    forum.server.federation_service = visibility.FederationService(a)
    return a


def test_a_person_registered_with_the_federation_on_takes_the_identity_human_key(forum, fed, gw):
    uid = _register(gw, key="7")
    assert fed.agent_of(uid) == "human:7" and fed.user_of("human:7") == uid
    assert gw.register("7", ANN)[1]["created"] is False  # again: same identity, same account
    assert (
        gw.register("human:7", dict(ANN, username="bob", email="bob@x.org"))[0] == 409
    )  # taken by ann
    assert gw.register("8", dict(ANN, username="bob", email="bob@x.org"))[0] == 200
    assert fed.agent_of(forum.users[1]) == "g1"


def test_a_person_with_a_human_identity_crossposts_with_its_own_identity(forum, fed, gw):
    uid = _register(gw, key="7")
    fed.set_destinations({"human:7": [{"member": "micro", "local_account_id": "501"}]})
    fed.export_outbox(0)
    status, out = gw.act(
        WHO,
        [
            {
                "action": "post",
                "text": "from a person",
                "crosspost_to": [{"member": "micro"}, {"member": "micro", "text": "dup"}],
            }
        ],
    )
    assert status == 200 and out["ok"]
    sent = fed.export_outbox(3)
    assert [
        (
            e.payload_type,
            e.target_member,
            e.payload["global_agent_id"],
            e.payload["target_account_id"],
            e.payload["text_excerpt"],
        )
        for e in sent
    ] == [("crosspost.v1", "micro", "human:7", "501", "from a person")]


def test_a_person_without_an_identity_never_leaves_and_never_gets_the_id_of_an_agent(
    forum, fed, gw
):
    forum.server.human.enabled = True
    uid = _register(gw)
    forum.server._federation_adapter = None  # registered while the federation was off: no identity
    forum.server._federation_adapter = fed
    with forum.session() as s:
        from YForum.YServer.federation.tables import FederationMembership

        for row in s.scalars(
            select(FederationMembership).where(FederationMembership.user_id == uid)
        ).all():
            s.delete(row)
        s.commit()
    fed._by_user.pop(uid, None)
    fed._accounts.pop("human:u1", None)
    assert fed.agent_of(uid) == f"human:local-{uid}" and fed.agent_of(forum.users[1]) == "g1"
    fed.export_outbox(0)
    gw.act(WHO, [{"action": "post", "text": "local only", "crosspost_to": [{"member": "micro"}]}])
    assert fed.export_outbox(3) == []


def test_persons_are_outside_the_rules_of_the_agents(forum, fed, gw):
    from YForum.YServer.federation.tables import FederationAttention, FederationMembership

    uid = _register(gw, key="7")
    with forum.session() as s:
        s.add(
            FederationMembership(
                user_id=forum.users[1],
                global_agent_id="g1",
                state="active",
                since_tick=0,
                reason="initial",
            )
        )
        for user_id in (forum.users[1], uid):
            s.get(User_mgmt, user_id).left_on = forum.server.current_round_id
        s.commit()
    assert fed.churned_agents(1) == ["g1"]
    fed.apply_attention(1, {"g1": 2.0, "human:7": 3.0})
    with forum.session() as s:
        assert [
            (r.user_id, r.multiplier) for r in s.scalars(select(FederationAttention)).all()
        ] == [(forum.users[1], 2.0)]


# -- offline ------------------------------------------------------------------------------------------------
def test_offline_applies_the_request_under_a_lock_and_refuses_while_the_server_runs(
    forum, tmp_path
):
    factory = lambda folder: forum.server  # noqa: E731
    run = lambda: False  # noqa: E731
    s, out = handle_offline(
        tmp_path, "register", {"key": "u1", "account": ANN}, factory, running=run
    )
    assert s == 200 and out["created"] is True and (tmp_path / "human_gateway.lock").exists()
    body = dict(WHO, actions=[{"action": "post", "text": "while stopped"}])
    s, out = handle_offline(tmp_path, "act", body, factory, running=run)
    assert s == 200 and out["ok"]
    with forum.session() as db:
        assert (
            db.scalars(select(Post).where(Post.tweet == "while stopped")).one().comment_to == "-1"
        )
    body = dict(WHO, actions=[{"action": "post", "text": "no"}])
    assert handle_offline(tmp_path, "act", body, factory, running=lambda: True)[0] == 409
    assert handle_offline(tmp_path, "state", WHO, factory, running=lambda: True)[0] == 409
    (tmp_path / "ray_ready.temp").write_text("ns\n")  # the marker of a running server
    assert handle_offline(tmp_path, "state", WHO, factory)[0] == 409
    (tmp_path / "ray_ready.temp").unlink()
    assert handle_offline(tmp_path, "reset", {}, factory)[0] == 409
    assert handle_offline(tmp_path, "act", [], factory)[0] == 400
    with forum.session() as db:
        assert db.scalars(select(Post).where(Post.tweet == "no")).first() is None


def test_an_offline_crosspost_leaves_at_the_first_barrier_after_the_restart(forum, fed, tmp_path):
    handle = lambda op, body: handle_offline(  # noqa: E731
        tmp_path, op, body, lambda folder: forum.server, running=lambda: False
    )
    assert handle("register", {"key": "7", "account": ANN})[0] == 200
    fed.set_destinations({"human:7": [{"member": "micro", "local_account_id": "501"}]})
    fed.export_outbox(0)  # the watermark exists
    action = {
        "action": "post",
        "text": "posted offline",
        "crosspost_to": [{"member": "micro", "text": "hi micro"}],
    }
    s, out = handle("act", dict(WHO, actions=[action]))
    assert s == 200 and out["ok"]
    sent = fed.export_outbox(5)  # the restarted server reaches its first barrier
    assert [
        (e.target_member, e.payload["text_excerpt"], e.payload["global_agent_id"]) for e in sent
    ] == [("micro", "hi micro", "human:7")]


def test_the_community_is_chosen_offline_too(forum, tmp_path):
    factory = lambda folder: forum.server  # noqa: E731
    run = lambda: False  # noqa: E731
    s, out = handle_offline(
        tmp_path,
        "register",
        {"key": "k9", "account": dict(ANN, username="offann", email="off@x.org")},
        factory,
        running=run,
    )
    assert s == 200, out
    body = {
        "username": "offann",
        "email": "off@x.org",
        "actions": [
            {"action": "post", "text": "off", "community": "sport"},
            {"action": "post", "text": "x", "community": "nowhere"},
        ],
    }
    s, out = handle_offline(tmp_path, "act", body, factory, running=run)
    assert s == 200 and [r["ok"] for r in out["results"]] == [True, False], out
