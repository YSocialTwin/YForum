"""F6.2: cross-post as an agent action (crosspost.mode = agent_action) on the forum server.

Port of ``YServerReddit/tests/federation_agent_crosspost_impl.py`` (the forum share of other agents' threads included, P5).
Skipped without the SDK."""

import pytest
from sqlalchemy import select

from tests.support import federation_sdk

federation_sdk.require()

from ysocial_federation.envelope import Envelope  # noqa: E402

from tests.support.federation_host import Forum  # noqa: E402
from YForum.YServer.classes.models import Post, Post_topics  # noqa: E402
from YForum.YServer.federation import visibility  # noqa: E402
from YForum.YServer.federation.adapter import YForumAdapter  # noqa: E402
from YForum.YServer.services.errors import InvalidRequest  # noqa: E402

pytestmark = pytest.mark.unit

DEST = {
    "g1": [
        {"member": "micro", "local_account_id": "201"},
        {"member": "dating", "local_account_id": "301"},
    ],
    "g2": [{"member": "micro", "local_account_id": "202"}],
}


@pytest.fixture()
def forum(tmp_path):
    return Forum(tmp_path)


def attach(forum, destinations=True, **kwargs):
    a = YForumAdapter("forum", 1, host=forum.server, accounts=forum.accounts, **kwargs)
    forum.server.services.config.extra["federation_adapter"] = a
    forum.server.federation_service = visibility.FederationService(a)
    if destinations:
        a.set_destinations({g: d for g, d in DEST.items()})
    return a


@pytest.fixture()
def agent(forum):
    return attach(forum, crosspost_mode="agent_action")


def post(forum, user, text, to=None, crosspost=True):
    extra = {}
    if crosspost:
        extra["crosspost"] = True
    if to is not None:
        extra["crosspost_to"] = to
    return forum.post(user, text, **extra)


def test_the_agent_sends_a_crosspost_with_its_own_text_to_each_chosen_destination(forum, agent):
    agent.export_outbox(0)
    post(
        forum,
        1,
        "original",
        to=[{"member": "micro", "text": "Title\nbody"}, {"member": "dating", "text": "hi there"}],
    )
    out = agent.export_outbox(3)
    assert [
        (e.payload_type, e.target_member, e.payload["target_account_id"], e.payload["text_excerpt"])
        for e in out
    ] == [
        ("crosspost.v1", "dating", "301", "hi there"),
        ("crosspost.v1", "micro", "201", "Title\nbody"),
    ]
    assert [e.seq for e in out] == [
        1,
        2,
    ]  # seq 0 belongs to the post itself: no content.v1 is sent for it
    assert all(e.source_member == "forum" and e.tick_emitted == 3 for e in out)
    assert out[0].payload["global_agent_id"] == "g1" and out[0].payload["source_ref"].startswith(
        "ysocial://1/forum/post/"
    )
    assert [e.fed_msg_id for e in agent.export_outbox(3)] == [
        e.fed_msg_id for e in out
    ]  # a retry sends the same messages
    assert agent.export_outbox(4) == []


def test_a_retry_keeps_the_account_even_if_the_destinations_changed(forum, agent):
    agent.export_outbox(0)
    post(forum, 1, "original", to=[{"member": "micro", "text": "x"}])
    first = agent.export_outbox(3)
    agent.set_destinations({})
    assert [e.to_dict() for e in agent.export_outbox(3)] == [e.to_dict() for e in first]


def test_a_destination_without_an_active_account_is_dropped(forum, agent):
    agent.export_outbox(0)
    post(
        forum,
        2,
        "two",
        to=[{"member": "micro", "text": "ok"}, {"member": "dating", "text": "no account"}],
    )
    out = agent.export_outbox(3)
    assert [(e.target_member, e.payload["target_account_id"]) for e in out] == [("micro", "202")]


def test_a_post_without_targets_in_agent_action_mode_sends_nothing_but_content_policy_all_still_does(
    forum, agent
):
    agent.export_outbox(0)
    post(forum, 1, "marked but nowhere", to=[])
    assert agent.export_outbox(3) != [] and agent.export_outbox(3)[0].payload_type == "content.v1"


def test_exposures_after_crossposts_never_reuse_a_sequence_number(forum):
    a = attach(forum, crosspost_mode="agent_action", export_policy="all", emit_exposures=True)
    a.export_outbox(0)
    post(forum, 1, "with xp", to=[{"member": "micro", "text": "t"}])
    post(forum, 2, "plain", crosspost=False)
    out = a.export_outbox(3)
    assert len({e.seq for e in out}) == len(out)
    assert sorted((e.payload_type, e.target_member) for e in out) == [
        ("content.v1", "coordinator"),
        ("crosspost.v1", "micro"),
    ]


def test_targets_are_ignored_in_coordinator_rule_mode(forum):
    a = attach(forum, destinations=False)
    a.export_outbox(0)
    post(forum, 1, "x", to=[{"member": "micro", "text": "t"}])
    out = a.export_outbox(3)
    assert [(e.payload_type, e.target_member) for e in out] == [("content.v1", "coordinator")]


def test_the_destinations_route(forum, agent):
    server, u = forum.server, forum.users
    assert server.federation_destinations({"user_id": u[1]})["destinations"] == ["dating", "micro"]
    # P15: platform and name of each member, additive
    assert [m["member"] for m in server.federation_destinations({"user_id": u[1]})["members"]] == [
        "dating",
        "micro",
    ]
    assert server.federation_destinations({"user_id": u[3]}) == {"destinations": [], "members": []}
    with pytest.raises(InvalidRequest) as err:
        server.federation_destinations({})
    assert err.value.status == 422


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        YForumAdapter("forum", 1, crosspost_mode="nope")


# -- P5: sharing another agent's thread (the forum share, re-enabled for federated agents) ----------------
def share(forum, user, post_id, text, to=None):
    body = {
        "user_id": forum.users[user],
        "post_id": post_id,
        "text": text,
        "emotions": [],
        "hashtags": [],
        "mentions": [],
        "tid": forum.server.current_round_id,
    }
    if to is not None:
        body.update(crosspost=True, crosspost_to=to)
    return forum.server.share(body)


def last_post_id(forum):
    with forum.session() as s:
        return s.scalars(select(Post).order_by(Post.seq.desc())).first().id


def test_the_share_route_is_closed_without_federation_and_without_the_option(forum):
    post(forum, 2, "words", crosspost=False)
    with pytest.raises(InvalidRequest) as err:
        share(forum, 1, last_post_id(forum), "nice")
    assert err.value.status == 403


def test_the_option_opens_the_share_route_without_federation(forum):
    forum.server.services.config.extra["share_enabled"] = True
    post(forum, 2, "words", crosspost=False)
    assert share(forum, 1, last_post_id(forum), "nice")["status"] == 200


def test_a_share_with_targets_leaves_as_a_crosspost_quoting_the_original_author(forum, agent):
    agent.export_outbox(0)
    post(forum, 2, "words of the second agent", crosspost=False)
    original = last_post_id(forum)
    assert (
        share(forum, 1, original, "so true", to=[{"member": "micro", "text": "so true"}])["status"]
        == 200
    )
    out = agent.export_outbox(3)
    assert [
        (e.payload_type, e.target_member, e.payload["global_agent_id"], e.payload["text_excerpt"])
        for e in out
    ] == [("crosspost.v1", "micro", "g1", "so true")]
    q = out[0].payload["quoted"]
    assert (
        q["global_agent_id"] == "g2"
        and q["member"] == "forum"
        and q["text_excerpt"] == "words of the second agent"
    )
    assert q["source_ref"] == f"ysocial://1/forum/post/{original}"
    assert [e.fed_msg_id for e in agent.export_outbox(3)] == [e.fed_msg_id for e in out]


def test_an_unmarked_share_never_leaves_and_an_unmapped_author_is_anonymous(forum, agent):
    agent.export_outbox(0)
    post(forum, 2, "words", crosspost=False)
    assert share(forum, 1, last_post_id(forum), "plain share")["status"] == 200
    assert agent.export_outbox(3) == []
    post(forum, 3, "from a non member", crosspost=False)
    agent._by_user.pop(forum.users[3], None)
    agent._accounts.pop("g3", None)
    assert (
        share(forum, 1, last_post_id(forum), "look", to=[{"member": "micro", "text": "look"}])[
            "status"
        ]
        == 200
    )
    q = agent.export_outbox(4)[0].payload["quoted"]
    assert q["global_agent_id"] is None and q["source_ref"] is None


def test_a_share_carries_the_topics_of_the_thread_it_shares(forum, agent):
    agent.export_outbox(0)
    post(forum, 2, "about sport", crosspost=False)
    original = last_post_id(forum)
    with forum.session() as s:
        s.add(Post_topics(post_id=original, topic_id=forum.topics[1]))
        s.commit()
    assert (
        share(forum, 1, original, "yes", to=[{"member": "micro", "text": "yes"}])["status"] == 200
    )
    assert agent.export_outbox(3)[0].payload["topics"] == ["sport"]


def test_quoting_a_materialised_thread_sends_the_exposure_first(forum):
    a = attach(forum, crosspost_mode="agent_action", emit_exposures=True)
    a.export_outbox(0)
    env = Envelope.create(
        1,
        "micro",
        "forum",
        2,
        0,
        "crosspost.v1",
        {
            "global_agent_id": "g2",
            "source_ref": "ysocial://1/micro/post/7",
            "kind": "post",
            "text_excerpt": "from micro",
            "image_ref": None,
            "topics": [],
            "lang": "en",
            "target_account_id": forum.users[2],
        },
    )
    a.ingest_inbox(3, [env])
    foreign = last_post_id(forum)
    assert (
        share(forum, 1, foreign, "agree", to=[{"member": "dating", "text": "agree"}])["status"]
        == 200
    )
    out = a.export_outbox(4)
    kinds = [(e.payload_type, e.payload.get("kind")) for e in out]
    assert kinds == [("exposure.v1", "interact"), ("crosspost.v1", "post")]
    assert (
        out[0].payload["viewer_global_agent_id"] == "g1"
        and out[0].payload["source_ref"] == "ysocial://1/micro/post/7"
    )
    assert out[1].payload["quoted"]["source_ref"] == "ysocial://1/micro/post/7"
    assert len({e.seq for e in out}) == 2
    assert [e.fed_msg_id for e in a.export_outbox(4)] == [e.fed_msg_id for e in out]
