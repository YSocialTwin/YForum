"""``common_interests`` and ``common_user_interests``.

Ported from the golden traces of ``s20_content`` (steps ``read common_interests ratio 0.5``, ``read common_user_interests
ratio 0.5``, ``read edge: user without interests common_interests`` and ``... common_user_interests`` (the ``[1, 2, 1, 2]``
anomaly of ``tests/parity/reference-anomalies.md``)).
"""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    f = MiniForum(sqlite_engine)
    r1 = f.round()
    me, u1, u2, u3, x = (f.user(n) for n in ("me", "u1", "u2", "u3", "x"))
    i1, i2, i3 = f.interest("i1"), f.interest("i2"), f.interest("i3")
    f.follow(me, u1)
    for user, interest in ((me, i1), (me, i1), (me, i2), (u1, i1), (u2, i2), (u3, i3)):
        f.user_interest(user, interest)  # ``me`` has i1 twice: it must count once
    p = {}
    p["p1"] = f.post(u1, r1)
    p["p2"] = f.post(u1, r1)
    p["p3"] = f.post(u2, r1)
    p["p4"] = f.post(u2, r1)
    p["p5"] = f.post(u3, r1)
    p["p6"] = f.post(me, r1)
    p["p7"] = f.post(u3, r1)
    for post, topics in (
        ("p1", (i1,)),
        ("p2", (i1, i2)),
        ("p3", (i1,)),
        ("p4", (i2, i3)),
        ("p5", (i3,)),
        ("p6", (i1,)),
        ("p7", (i1, i2)),
    ):
        for topic in topics:
            f.topic(p[post], topic)
    f.react(u1, p["p3"], "dislike")
    f.react(u1, p["p4"], "like")
    f.react(u2, p["p4"], "like")
    f.react(u2, p["p5"], "like")
    f.react(u3, p["p1"], "like")  # u3 shares no interest with ``me``
    f.u = dict(me=me, x=x)
    f.p = p
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def read(forum, mode, **body):
    body = {"mode": mode, "uid": forum.u["me"], "visibility_rounds": 9, "limit": 4, **body}
    return forum.services.recommendation_service.read(body)


def names(forum, ids):
    back = {v: k for k, v in forum.p.items()}
    return [back[i] for i in ids]


def test_common_interests_most_matching_topics_first_ties_newest_first(forum):
    """Followed accounts (u1): p2 matches two topics, p1 one. Others: p7 two, then p4 and p3 one each, newest first."""
    got = read(forum, "common_interests", followers_ratio=0.5)
    assert names(forum, got) == ["p2", "p1", "p7", "p4"]


def test_a_topic_the_user_does_not_follow_does_not_count_and_own_posts_are_out(forum):
    got = names(forum, read(forum, "common_interests", followers_ratio=0.5, limit=20))
    assert "p5" not in got and "p6" not in got  # p5 only has the topic i3, p6 is the user's own
    assert got == ["p2", "p1", "p7", "p4", "p3"]


def test_common_interests_second_list_needs_a_positive_quota(forum):
    assert names(forum, read(forum, "common_interests")) == [
        "p2",
        "p1",
    ]  # ratio 1: followed accounts only
    # ratio 0: no followed list; the second list is the accounts that are not followed
    assert names(forum, read(forum, "common_interests", followers_ratio=0)) == ["p7", "p4", "p3"]


def test_a_user_without_interests_gets_nothing_from_common_interests(forum):
    assert read(forum, "common_interests", uid=forum.u["x"], followers_ratio=0.5) == []


def test_common_user_interests_counts_reactions_of_users_with_shared_interests(forum):
    """Followed users with a common interest (u1): p4 and p3, newest first. Others (u2): p5 and p4, newest first.

    The two lists are not merged: p4 appears in both. u3 shares no interest with the user, its reaction is ignored.
    """
    got = read(forum, "common_user_interests", followers_ratio=0.5)
    assert names(forum, got) == ["p4", "p3", "p5", "p4"]
    assert names(forum, read(forum, "common_user_interests")) == ["p4", "p3"]


def test_without_reactions_to_show_the_oldest_posts_come_twice(forum):
    """Golden ``user without interests common_user_interests``: ``[1, 2, 1, 2]`` (one fallback per list)."""
    got = read(forum, "common_user_interests", uid=forum.u["x"], followers_ratio=0.5)
    assert names(forum, got) == ["p1", "p2", "p1", "p2"]
    assert names(forum, read(forum, "common_user_interests", uid=forum.u["x"])) == [
        "p1",
        "p2",
        "p3",
        "p4",
    ]
