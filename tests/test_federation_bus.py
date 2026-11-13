"""Bus and membership of the forum federation (F3.4b of the reference): export, ingest, membership, invisibility.

Port of ``YServerReddit/tests/federation_bus_impl.py``: the same cases on the services of YForum. No coordinator, no network;
skipped when the SDK is not installed. Integer ids became UUIDs (``Forum.users[1]`` is the id of ``u1``).
"""

import pytest
from sqlalchemy import select

from tests.support import federation_sdk

federation_sdk.require()

from ysocial_federation.envelope import Envelope  # noqa: E402
from ysocial_federation.schemas import MembershipChange  # noqa: E402

from tests.support.federation_host import Forum  # noqa: E402
from YForum.YServer.classes.models import (  # noqa: E402
    NO_VALUE,
    Follow,
    Interests,
    Post,
    Post_topics,
    Reactions,
    Recommendations,
    Round,
    StressReward,
    User_mgmt,
)
from YForum.YServer.federation.adapter import YForumAdapter  # noqa: E402
from YForum.YServer.federation.tables import (  # noqa: E402
    FederationMembership,
    FederationQuoted,
    FederationRef,
    FederationTopic,
    FederationTopicOrigin,
)

pytestmark = pytest.mark.unit


@pytest.fixture()
def forum(tmp_path):
    return Forum(tmp_path)


def attach(forum, **kwargs):
    adapter = YForumAdapter("forum", 1, host=forum.server, accounts=forum.accounts, **kwargs)
    forum.server.services.config.extra["federation_adapter"] = adapter
    return adapter


@pytest.fixture()
def adapter(forum):
    return attach(forum)


def crosspost(seq, target, text="hello", tick=4, topics=()):
    return Envelope.create(
        1,
        "micro",
        "forum",
        tick,
        seq,
        "crosspost.v1",
        {
            "global_agent_id": "g9",
            "source_ref": f"ysocial://1/micro/post/{seq}",
            "kind": "post",
            "text_excerpt": text,
            "image_ref": None,
            "topics": list(topics),
            "lang": "en",
            "target_account_id": target,
        },
    )


def posts_by_seq(s):
    return s.scalars(select(Post).order_by(Post.seq)).all()


def test_the_post_flag_is_ignored_without_a_federation(forum):
    forum.post(1, "a", crosspost=True)
    with forum.session() as s:
        assert forum.server.services.config.extra.get("federation_adapter") is None
        assert s.scalar(select(Post.id)) is not None


def test_export_only_marked_posts_in_a_stable_order(forum, adapter):
    adapter.export_outbox(0)  # fixes the watermark
    forum.post(1, "not marked")
    forum.post(2, "marked two", crosspost=True)
    forum.post(1, "marked one", crosspost=True)
    out = adapter.export_outbox(3)
    assert [(e.seq, e.payload["text_excerpt"], e.payload["global_agent_id"]) for e in out] == [
        (0, "marked two", "g2"),
        (1, "marked one", "g1"),
    ]
    assert out[0].payload["lang"] == "it" and out[0].payload["source_ref"].startswith(
        "ysocial://1/forum/post/"
    )
    assert out[0].target_member == "coordinator" and out[0].tick_emitted == 3
    again = adapter.export_outbox(3)  # a retry of the same tick: the same messages, same ids
    assert [e.fed_msg_id for e in again] == [e.fed_msg_id for e in out]
    assert adapter.export_outbox(4) == []  # exported once


def test_export_all_policy_skips_old_comments_dormant_and_federated_posts(forum):
    a = attach(forum, export_policy="all")
    rid = forum.server.current_round_id
    with forum.session() as s:
        s.add(Post(tweet="old", round=rid, user_id=forum.users[1], comment_to=NO_VALUE))
        s.commit()
    a.export_outbox(0)
    root = forum.post(1, "new root")
    forum.post(3, "dormant author")
    with forum.session() as s:
        s.add(
            Post(
                tweet="a reply", round=rid, user_id=forum.users[1], comment_to=root, thread_id=root
            )
        )
        s.commit()
    a.apply_membership([MembershipChange("g3", "dormant", 0, "initial")])
    assert a.ingest_inbox(2, [crosspost(0, forum.users[2])]).materialized == 1
    out = a.export_outbox(5)
    assert [e.payload["text_excerpt"] for e in out] == [
        "new root"
    ]  # no old post, reply, dormant or federated post


def test_ingest_materialises_once_with_a_reference(forum, adapter):
    inbox = [crosspost(0, forum.users[1], "from the forum"), crosspost(1, forum.users[2], "second")]
    r1 = adapter.ingest_inbox(5, inbox)
    assert (r1.materialized, r1.duplicates, r1.skipped_total) == (2, 0, 0)
    r2 = adapter.ingest_inbox(5, inbox)  # INV-05: the same messages again change nothing
    assert (r2.materialized, r2.duplicates) == (0, 2)
    with forum.session() as s:
        posts = posts_by_seq(s)
        assert [(p.tweet, p.user_id, p.comment_to, p.thread_id == p.id) for p in posts] == [
            ("from the forum", forum.users[1], NO_VALUE, True),
            ("second", forum.users[2], NO_VALUE, True),
        ]
        refs = {r.local_id: r for r in s.scalars(select(FederationRef)).all()}
        assert [
            (refs[p.id].local_kind, refs[p.id].source_ref, refs[p.id].fed_msg_id) for p in posts
        ] == [
            ("post", "ysocial://1/micro/post/0", inbox[0].fed_msg_id),
            ("post", "ysocial://1/micro/post/1", inbox[1].fed_msg_id),
        ]


def test_ingest_skips_unknown_and_dormant_accounts_and_unsupported_messages(forum, adapter):
    adapter.apply_membership([MembershipChange("g2", "dormant", 0, "initial")])
    content = Envelope.create(
        1,
        "micro",
        "forum",
        4,
        9,
        "content.v1",
        {
            "global_agent_id": "g1",
            "source_ref": "ysocial://1/micro/post/9",
            "kind": "post",
            "text_excerpt": "x",
            "image_ref": None,
            "topics": [],
            "lang": "en",
        },
    )
    r = adapter.ingest_inbox(
        5,
        [
            crosspost(0, forum.users[2]),
            crosspost(1, "no-such-account"),
            content,
            crosspost(2, forum.users[3]),
        ],
    )
    assert r.materialized == 1 and r.skipped == {"skipped_ineligible": 2, "skipped_unsupported": 1}


def test_membership_is_stored_and_updated(forum, adapter):
    adapter.apply_membership(
        [
            MembershipChange("g1", "dormant", 0, "initial"),
            MembershipChange("g2", "active", 0, "initial"),
            MembershipChange("zzz", "active", 0, "initial"),
        ]
    )
    adapter.apply_membership([MembershipChange("g1", "active", 24, "join")])
    with forum.session() as s:
        rows = {
            r.user_id: (r.state, r.since_tick, r.reason)
            for r in s.scalars(select(FederationMembership)).all()
        }
    assert rows == {
        forum.users[1]: ("active", 24, "join"),
        forum.users[2]: ("active", 0, "initial"),
    }
    adapter.apply_membership([MembershipChange("g2", "left", 48, "churn")])
    assert adapter.inactive_user_ids() == [forum.users[2]]


def test_dormant_accounts_are_invisible_and_clients_get_their_ids(forum):
    from YForum.YServer.federation import visibility

    forum.server.simulation_config  # the federation is switched on below, as build_gate does
    adapter = attach(forum)
    forum.server._federation_adapter = adapter
    forum.server.federation_service = visibility.FederationService(adapter)
    visibility.install()
    try:
        forum.post(1, "visible")
        forum.post(2, "hidden")

        def authors_read():
            res = forum.server.read(
                {
                    "limit": 10,
                    "mode": "rchrono_popularity",
                    "visibility_rounds": 100,
                    "uid": forum.users[3],
                    "followers_ratio": 1,
                }
            )
            flat = [x for part in res for x in (part if isinstance(part, list) else [part])]
            with forum.session() as s:
                return {
                    s.get(Post, str(i)).user_id for i in flat if s.get(Post, str(i)) is not None
                }

        assert authors_read() == {forum.users[1], forum.users[2]}  # nothing hidden yet
        adapter.apply_membership([MembershipChange("g2", "dormant", 0, "initial")])
        assert forum.server.federation_inactive_users() == {"inactive": [forum.users[2]]}
        assert authors_read() == {forum.users[1]}
        sug = forum.server.follow_suggestions(
            {"user_id": forum.users[3], "n_neighbors": 5, "leaning_biased": 0, "mode": "random"}
        )
        assert forum.users[2] not in {str(k) for k in sug}
    finally:
        visibility.uninstall()
        forum.server._federation_adapter = None


def test_affective_report_reads_native_stress_reward(forum, adapter):
    adapter.apply_membership(
        [
            MembershipChange("g1", "active", 0, "initial"),
            MembershipChange("g2", "active", 0, "initial"),
            MembershipChange("g3", "dormant", 0, "initial"),
        ]
    )
    post_id = forum.post(1, "one")
    with forum.session() as s:
        r0 = s.get(Round, forum.server.current_round_id)
        r1 = Round(day=r0.day, hour=r0.hour + 1)
        d1 = Round(day=r0.day + 1, hour=0)
        s.add_all([r1, d1])
        s.flush()
        rows = [
            ("stress", 0.4, "aggregate", r0.id),
            ("stress", 0.3, "variation", r1.id),
            ("stress", -0.1, "variation", r1.id),
            ("reward", 0.9, "variation", r1.id),
            ("reward", 0.5, "variation", r1.id),  # clamped to 1
            ("stress", 0.7, "variation", d1.id),
        ]  # next day: not in the report of day 0
        for i, (var, val, typ, tid) in enumerate(rows):
            s.add(
                StressReward(
                    id=f"s{i}", uid=forum.users[1], variable=var, value=val, type=typ, tid=tid
                )
            )
        s.add(Reactions(round=r0.id, user_id=forum.users[1], post_id=post_id, type="like"))
        s.add(Recommendations(user_id=forum.users[1], post_ids="a,b,c", round=r0.id))
        s.commit()
        day = r0.day
        before = s.query(StressReward).count()
    samples = {x.global_agent_id: x for x in adapter.affective_report(day)}
    with forum.session() as s:
        assert s.query(StressReward).count() == before  # read only
    assert set(samples) == {"g1", "g2"}  # the dormant account is not reported
    s1, s2 = samples["g1"], samples["g2"]
    assert (s1.stress, s1.reward, s1.day) == (pytest.approx(0.6), 1.0, day)
    assert s1.actions == 2 and s1.exposures == 3
    assert (s2.stress, s2.reward, s2.actions, s2.exposures) == (0.0, 0.0, 0, 0)
    assert adapter.affective_report(day + 7) == []


def test_attention_multipliers_are_stored_per_account_and_served_to_the_clients(forum, adapter):
    from YForum.YServer.federation import visibility

    forum.server.federation_service = visibility.FederationService(adapter)
    adapter.apply_attention(1, {"g1": 1.5, "g2": 1.0, "g3": 0.4, "nobody": 3.0})
    assert adapter.attention_multipliers() == {
        forum.users[1]: 1.5,
        forum.users[3]: 0.4,
    }  # 1.0 needs no row, unknown agents are ignored
    assert forum.server.federation_attention() == {
        "multipliers": {forum.users[1]: 1.5, forum.users[3]: 0.4}
    }
    adapter.apply_attention(2, {"g2": 2.0})  # a new day replaces the previous multipliers
    assert adapter.attention_multipliers() == {forum.users[2]: 2.0}
    adapter.apply_attention(3, {})
    assert adapter.attention_multipliers() == {} and forum.server.federation_attention() == {
        "multipliers": {}
    }


def test_exposures_are_emitted_only_when_asked_and_only_for_materialised_crossposts(forum):
    a = attach(forum, emit_exposures=True)
    u = forum.users
    a.ingest_inbox(
        1, [crosspost(0, u[1], "from the micro")]
    )  # a post of g1 on this platform, source micro/post/0
    rid = forum.server.current_round_id
    with forum.session() as s:
        ref_post = s.scalar(select(Post))
        s.add(Post(tweet="native", round=rid, user_id=u[1], comment_to=NO_VALUE))
        s.add(Follow(user_id=u[2], follower_id=u[1], round=rid, action="follow"))
        s.add(Follow(user_id=u[3], follower_id=u[1], round=rid, action="follow"))
        s.add(Follow(user_id=u[1], follower_id=u[3], round=rid, action="follow"))
        s.add(Recommendations(user_id=u[2], post_ids=f"{ref_post.id},77", round=rid))
        s.add(
            Recommendations(user_id=u[1], post_ids=f"{ref_post.id}", round=rid)
        )  # the author: not a viewer
        s.add(Recommendations(user_id=u[3], post_ids="77", round=rid))  # not a cross-post
        s.add(Reactions(round=rid, user_id=u[3], post_id=ref_post.id, type="like"))
        s.commit()
        day, hour = s.get(Round, rid).day, s.get(Round, rid).hour
    tick = a.to_tick((day, hour))
    out = [e for e in a.export_outbox(tick) if e.payload_type == "exposure.v1"]
    got = [
        (
            e.payload["viewer_global_agent_id"],
            e.payload["kind"],
            e.payload["tie"],
            e.payload["exact"],
        )
        for e in out
    ]
    assert got == [("g2", "view", "follow", False), ("g3", "interact", "mutual", True)]
    assert all(
        e.payload["source_ref"] == "ysocial://1/micro/post/0"
        and e.payload["tick"] == tick
        and e.target_member == "coordinator"
        for e in out
    )
    assert [e.fed_msg_id for e in a.export_outbox(tick) if e.payload_type == "exposure.v1"] == [
        e.fed_msg_id for e in out
    ]  # retry: same
    assert a.export_outbox(tick + 1) == []  # nothing new in the next round
    a.apply_membership([MembershipChange("g2", "dormant", 0, "initial")])
    with a._session() as s:
        assert a._exposure_rows(s, tick)  # fixed log: a retry does not recompute


def test_exposures_off_by_default(forum, adapter):
    adapter.ingest_inbox(1, [crosspost(0, forum.users[1])])
    with forum.session() as s:
        s.add(
            Recommendations(
                user_id=forum.users[2], post_ids="x", round=forum.server.current_round_id
            )
        )
        s.commit()
    assert adapter.export_outbox(0) == [] and adapter.emit_exposures is False


def test_local_churn_is_reported_for_accounts_the_federation_sees_as_active(forum, adapter):
    adapter.apply_membership(
        [
            MembershipChange("g1", "active", 0, "initial"),
            MembershipChange("g2", "active", 0, "initial"),
            MembershipChange("g3", "dormant", 0, "initial"),
        ]
    )
    assert adapter.churned_agents(0) == []
    rid = forum.server.current_round_id
    with forum.session() as s:
        day = s.get(Round, rid).day
        for i in (1, 3):
            s.get(User_mgmt, forum.users[i]).left_on = rid
        s.commit()
    assert adapter.churned_agents(day) == ["g1"]  # g3 is dormant for the federation: not reported
    assert adapter.churned_agents(day + 9) == ["g1"] and adapter.churned_agents(-1) == []


def test_cross_post_goes_to_the_topic_in_common_with_the_lowest_id(forum, adapter):
    # the forum has no community table: a community is a topic (guide 4.6 read against the code)
    u, t = forum.users, forum.topics
    adapter.ingest_inbox(
        5,
        [
            crosspost(
                0, u[1], topics=["cinema", "music", "unknown"]
            ),  # music (2) and Cinema (3) in common: 2
            crosspost(1, u[1], topics=["CINEMA"]),  # only Cinema, case-insensitive
            crosspost(2, u[1], topics=["chess"]),
        ],
    )  # none: the default board, no topic
    with forum.session() as s:
        posts = posts_by_seq(s)
        topics = {
            p.id: [
                x.topic_id
                for x in s.scalars(select(Post_topics).where(Post_topics.post_id == p.id)).all()
            ]
            for p in posts
        }
    assert [topics[p.id] for p in posts] == [[t[2]], [t[3]], []]


def test_a_quoted_crosspost_is_written_with_the_attribution_and_keeps_the_reference(forum, adapter):
    q = {
        "author_name": "ann",
        "global_agent_id": "gx",
        "member": "microblogging",
        "source_ref": "ysocial://1/microblogging/post/4",
        "text_excerpt": "original words",
    }
    env = crosspost(0, forum.users[1], "agreed")
    env = Envelope.create(
        1,
        env.source_member,
        env.target_member,
        env.tick_emitted,
        0,
        "crosspost.v1",
        dict(env.payload, quoted=q),
    )
    assert adapter.ingest_inbox(5, [env]).materialized == 1
    assert adapter.ingest_inbox(5, [env]).duplicates == 1  # INV-05
    with forum.session() as s:
        post = posts_by_seq(s)[-1]
        assert post.tweet == "agreed\n↪ ann @ microblogging: «original words»"
        row = s.get(FederationQuoted, post.id)
        assert (row.author_name, row.global_agent_id, row.member, row.source_ref) == (
            "ann",
            "gx",
            "microblogging",
            "ysocial://1/microblogging/post/4",
        )
    long = dict(q, text_excerpt="w" * 280)
    env2 = Envelope.create(
        1,
        env.source_member,
        env.target_member,
        env.tick_emitted,
        1,
        "crosspost.v1",
        dict(env.payload, quoted=long, text_excerpt="x" * 280),
    )
    adapter.ingest_inbox(5, [env2])
    with forum.session() as s:
        assert len(posts_by_seq(s)[-1].tweet) <= 500


def test_topic_migration_creates_the_missing_topic_once_and_attaches_it(forum, adapter):
    adapter.topic_migration = True
    u = forum.users[1]
    envs = [
        crosspost(0, u, topics=["Chess"]),
        crosspost(1, u, topics=["chess"]),
        crosspost(2, u, topics=["music"]),
    ]
    adapter.ingest_inbox(5, envs)
    adapter.ingest_inbox(5, envs)  # INV-05: the same messages again create nothing
    with forum.session() as s:
        chess = [i for i in s.scalars(select(Interests)).all() if i.interest == "Chess"]
        assert len(chess) == 1
        posts = posts_by_seq(s)[-3:]
        got = [
            [
                x.topic_id
                for x in s.scalars(select(Post_topics).where(Post_topics.post_id == p.id)).all()
            ]
            for p in posts
        ]
        assert (
            got[0] == got[1] == [chess[0].iid] and len(got[2]) == 1 and got[2] != [chess[0].iid]
        )  # music exists already: a local topic wins
        row = s.get(FederationTopic, "chess")
        assert row.created_tick == 5 and row.source_member == envs[0].source_member
    adapter.ingest_inbox(6, [crosspost(3, u, topics=["a very long topic name that overflows"])])
    with forum.session() as s:
        assert any(i.interest == "a very long topic na" for i in s.scalars(select(Interests)).all())


def test_without_topic_migration_nothing_is_created(forum, adapter):
    with forum.session() as s:
        before = len(s.scalars(select(Interests)).all())
    adapter.ingest_inbox(5, [crosspost(0, forum.users[1], topics=["brand new"])])
    with forum.session() as s:
        assert len(s.scalars(select(Interests)).all()) == before


def test_long_topic_names_that_collide_after_the_cut_stay_distinct_and_stable(forum, adapter):
    """P1.3: `interests.interest` has 20 characters; two different long names with the same first 20 never merge."""
    adapter.topic_migration = True
    u = forum.users[1]
    one, two = "climate change policy reform", "climate change policy analysis"
    envs = [
        crosspost(0, u, topics=[one]),
        crosspost(1, u, topics=[two]),
        crosspost(2, u, topics=[one.upper()]),
    ]
    adapter.ingest_inbox(5, envs)
    adapter.ingest_inbox(5, envs)  # INV-05
    adapter.ingest_inbox(
        6, [crosspost(3, u, topics=[two]), crosspost(4, u, topics=[one])]
    )  # new messages, same names
    with forum.session() as s:
        names = [
            i.interest
            for i in s.scalars(select(Interests)).all()
            if i.interest.lower().startswith("climate chang")
        ]
        assert len(names) == 2 and len(set(names)) == 2 and all(len(n) <= 20 for n in names)
        assert "climate change polic" in [n.lower() for n in names] and any("~" in n for n in names)
        origins = {o.original: o.name for o in s.scalars(select(FederationTopicOrigin)).all()}
        assert set(origins) == {one, two} and set(origins.values()) == set(names)
        posts = posts_by_seq(s)[-5:]
        got = [
            tuple(
                x.topic_id
                for x in s.scalars(select(Post_topics).where(Post_topics.post_id == p.id)).all()
            )
            for p in posts
        ]
    assert (
        got[0] == got[2] == got[4]
        and got[1] == got[3]
        and got[0] != got[1]
        and all(len(g) == 1 for g in got)
    )


def test_adapter_conformance_suite(forum):
    from ysocial_federation.testing.conformance import ConformanceCase, run_all

    uid = forum.users[1]

    def sample_inbox(a, tick):
        return [
            Envelope.create(
                1,
                "micro",
                "forum",
                tick - 1,
                seq,
                "crosspost.v1",
                {
                    "global_agent_id": "1",
                    "source_ref": f"ysocial://1/micro/post/{tick}-{seq}",
                    "kind": "post",
                    "text_excerpt": "x",
                    "image_ref": None,
                    "topics": [],
                    "lang": "en",
                    "target_account_id": uid,
                },
            )
            for seq in range(3)
        ]

    def factory():
        return YForumAdapter("forum", 1, host=forum.server)

    case = ConformanceCase(
        factory,
        (0, 0),
        lambda r: (r[0], r[1] + 1) if r[1] < 23 else (r[0] + 1, 0),
        "forum",
        1,
        agent_ids=["1", "2"],
        sample_inbox=sample_inbox,
    )
    assert "ingest_is_idempotent" in run_all(case)
