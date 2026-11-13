"""``rchrono_followers`` and ``rchrono_followers_popularity``: followed accounts first (quota ``followers_ratio``),
then everybody else; which accounts count as followed.

Ported from the golden traces of ``s20_content`` (steps ``read rchrono_followers ratio 0.5``, ``ratio 1 (followed only)``,
``read edge: ratio 0 / above 1 / negative``, ``user without followers``).
"""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    """``me`` follows ``f1`` and ``f2``; ``x`` is followed by nobody. Posts are created in the order of the list."""
    f = MiniForum(sqlite_engine)
    r1, r2 = f.round(), f.round()
    me, f1, f2, x = f.user("me"), f.user("f1"), f.user("f2"), f.user("x")
    f.follow(me, f1)
    f.follow(me, f2)
    posts = {
        "f1a": f.post(f1, r1, reactions=1),
        "x1": f.post(x, r1, reactions=5),
        "f2a": f.post(f2, r1),
        "mine": f.post(me, r2),
        "x2": f.post(x, r2, reactions=2),
        "f1b": f.post(f1, r2, reactions=2),
    }
    f.u = dict(me=me, f1=f1, f2=f2, x=x)
    f.p = posts
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def read(forum, mode, **body):
    body = {"mode": mode, "uid": forum.u["me"], "visibility_rounds": 9, **body}
    return forum.services.recommendation_service.read(body)


def names(forum, ids):
    back = {v: k for k, v in forum.p.items()}
    return [back[i] for i in ids]


def test_followed_accounts_fill_the_quota_then_everybody_else_newest_first(forum):
    got = read(forum, "rchrono_followers", limit=4, followers_ratio=0.5)
    # quota int(4 * 0.5) = 2 from followed accounts (newest first), 2 more from the rest without repeats
    assert names(forum, got) == ["f1b", "f2a", "x2", "x1"]


def test_ratio_one_or_more_takes_everything_from_followed_accounts(forum):
    for ratio in (1, 1.5, "oops", None):
        body = {} if ratio is None else {"followers_ratio": ratio}
        got = read(forum, "rchrono_followers", limit=4, **body)
        assert names(forum, got) == [
            "f1b",
            "f2a",
            "f1a",
        ]  # only three posts of followed accounts exist


def test_ratio_zero_is_everybody_newest_first(forum):
    got = read(forum, "rchrono_followers", limit=3, followers_ratio=0)
    assert names(forum, got) == ["f1b", "x2", "f2a"]


def test_a_negative_ratio_makes_the_follower_list_unbounded(forum):
    """Golden ``ratio negative``: ``int(4 * -0.5) = -2`` is an unbounded SQL limit, the rest is ``4 - (-2) = 6``."""
    got = read(forum, "rchrono_followers", limit=4, followers_ratio=-0.5)
    assert names(forum, got) == ["f1b", "f2a", "f1a", "x2", "x1"]


def test_the_popularity_variant_orders_each_list_by_reactions_first(forum):
    got = read(forum, "rchrono_followers_popularity", limit=4, followers_ratio=0.5)
    assert names(forum, got) == ["f1b", "f1a", "x1", "x2"]


def test_the_user_has_no_followed_accounts(forum):
    """Golden ``user without followers``: ratio 1 gives nothing, ratio 0.5 gives the second list only."""
    x = forum.u["x"]
    assert read(forum, "rchrono_followers", uid=x, limit=4) == []
    got = read(forum, "rchrono_followers", uid=x, limit=4, followers_ratio=0.5)
    assert names(forum, got) == ["f1b", "mine"]


def test_an_account_counts_as_followed_when_the_pair_has_an_odd_number_of_rows(forum):
    """``get_follows``: follow, unfollow leaves the pair with two rows, which does not count; a third row (follow) does."""
    me, f1 = forum.u["me"], forum.u["f1"]
    forum.follow(me, f1, "unfollow")
    got = read(forum, "rchrono_followers", limit=9)
    assert names(forum, got) == ["f2a"]
    forum.follow(me, f1, "follow")
    got = read(forum, "rchrono_followers", limit=9)
    assert names(forum, got) == ["f1b", "f2a", "f1a"]


def test_the_edge_is_stored_as_in_the_reference(forum):
    """``follow.user_id`` follows ``follow.follower_id`` (Q-23): the viewer's followed accounts are the second column."""
    me, f1 = forum.u["me"], forum.u["f1"]
    forum.follow(f1, me)  # f1 follows me: does not make f1 a followed account of me twice
    assert names(forum, read(forum, "rchrono_followers", limit=9)) == ["f1b", "f2a", "f1a"]
    assert read(forum, "rchrono_followers", uid=f1, limit=9) == [forum.p["mine"]]


def test_a_long_exclusion_list_gives_the_same_answer(forum, monkeypatch):
    """The second list leaves out the first; past ``MAX_EXCLUDED`` ids the exclusion is applied after the query."""
    from YForum.YServer.repositories import sql_recsys

    expected = read(forum, "rchrono_followers", limit=5, followers_ratio=0.6)
    monkeypatch.setattr(sql_recsys, "MAX_EXCLUDED", 1)
    assert read(forum, "rchrono_followers", limit=5, followers_ratio=0.6) == expected
