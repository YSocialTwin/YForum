"""``similar_users_react`` and ``similar_users_posts``.

Ported from the golden traces of ``s20_content`` (steps ``read similar_users_react``, ``read similar_users_posts``,
``read edge: unknown uid similar_users_react -> reference 500``, ``... similar_users_posts -> reference 500``).

The reference computes the "similar user" with an aggregate query that has no ``GROUP BY`` (``tests/parity/recsys-tiebreak.md``,
Q-24): it answers one user, the first (lowest ``seq``) other than the viewer, whatever the profiles are. The tests pin that.
"""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.ids import new_id
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    f = MiniForum(sqlite_engine)
    r1 = f.round()
    first = f.user("first", leaning="right", age=70)
    me = f.user("me", leaning="left", age=30)
    twin = f.user("twin", leaning="left", age=30)  # the same profile as the viewer
    p = {}
    p["p1"] = f.post(first, r1)
    p["p2"] = f.post(me, r1)
    p["p3"] = f.post(twin, r1)
    p["p4"] = f.post(first, r1)
    f.react(first, p["p3"], "like")
    f.react(first, p["p2"], "like")
    f.react(first, p["p1"], "dislike")  # only likes count in similar_users_react
    f.u = dict(first=first, me=me, twin=twin)
    f.p = p
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def read(forum, mode, **body):
    body = {"mode": mode, "uid": forum.u["me"], "visibility_rounds": 9, "limit": 5, **body}
    return forum.services.recommendation_service.read(body)


def names(forum, ids):
    back = {v: k for k, v in forum.p.items()}
    return [back[i] for i in ids]


def test_the_similar_user_is_the_first_other_user_not_the_closest_profile(forum):
    """The viewer's twin is not chosen: ``first`` (created first) is, so its posts come out, newest first."""
    assert names(forum, read(forum, "similar_users_posts")) == ["p4", "p1"]


def test_similar_users_react_ranks_by_likes_of_that_user_newest_first(forum):
    assert names(forum, read(forum, "similar_users_react")) == ["p3", "p2"]


def test_the_viewer_that_is_first_gets_the_second_user(forum):
    me_first = read(forum, "similar_users_posts", uid=forum.u["first"])
    assert names(forum, me_first) == ["p2"]  # the first user other than ``first`` is ``me``


def test_no_reaction_to_show_falls_back_to_the_oldest_posts(forum):
    got = read(forum, "similar_users_react", uid=forum.u["first"], limit=3)
    assert names(forum, got) == ["p1", "p2", "p3"]  # ``me`` liked nothing


def test_limit_zero_is_empty_and_unknown_users_fail(forum):
    assert read(forum, "similar_users_react", limit=0) == []
    assert read(forum, "similar_users_posts", limit=0) == []
    for mode in ("similar_users_react", "similar_users_posts"):
        with pytest.raises(InvalidRequest) as error:
            read(forum, mode, uid=new_id())
        assert error.value.status == 500
        with pytest.raises(InvalidRequest):
            read(forum, mode, uid=None)


def test_articles_restrict_the_posts_to_news(forum, sqlite_engine):
    from sqlalchemy import text

    news = forum.article()
    with sqlite_engine.begin() as conn:
        conn.execute(
            text("UPDATE post SET news_id = :n WHERE id = :p"),
            {"n": news, "p": forum.p["p4"]},
        )
    assert names(forum, read(forum, "similar_users_posts", articles=True)) == ["p4"]
    assert names(
        forum, read(forum, "similar_users_react", articles=True, uid=forum.u["first"])
    ) == ["p4"]
