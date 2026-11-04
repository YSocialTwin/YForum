"""``/search`` and ``/read_mentions``.

Ported from the golden traces of ``s20_content`` (steps ``search normal``, ``search edge: ...``, ``read_mentions normal``,
``read_mentions edge: ...``). Both routes draw at random in the reference (``ORDER BY random()``); here the draw comes from
the injected generator, so the tests check sizes and membership, not an order.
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
    r1, r2, r3 = f.round(), f.round(), f.round()
    me, a, b, quiet = f.user("me"), f.user("a"), f.user("b"), f.user("quiet")
    tags = [f.hashtag(f"t{i}") for i in range(12)]
    p = {}
    p["mine1"] = f.post(me, r1)
    p["mine2"] = f.post(me, r3)
    p["a1"] = f.post(a, r1)
    p["a2"] = f.post(a, r3)
    p["b1"] = f.post(b, r2)
    p["quiet"] = f.post(quiet, r3)
    f.tag(p["mine1"], tags[0])
    f.tag(p["mine2"], tags[0])  # the same hashtag twice: still one hashtag
    f.tag(p["a1"], tags[0])
    f.tag(p["a1"], tags[1])
    f.tag(p["a2"], tags[0])
    f.tag(p["b1"], tags[1])  # a hashtag the user never used
    f.tag(p["mine1"], tags[2])
    f.tag(p["b1"], tags[2])
    f.u = dict(me=me, a=a, b=b, quiet=quiet)
    f.p = p
    f.tags = tags
    f.r = (r1, r2, r3)
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def search(forum, **body):
    body = {"uid": forum.u["me"], "visibility_rounds": 99, **body}
    return forum.services.recommendation_service.search(body)


def names(forum, ids):
    back = {v: k for k, v in forum.p.items()}
    return sorted(back[i] for i in ids)


def test_search_returns_posts_of_others_with_hashtags_the_user_used(forum):
    got = search(forum)
    assert names(forum, got) == ["a1", "a2", "b1"]  # the user used t0 and t2, not t1


def test_a_post_with_two_of_the_hashtags_comes_once_per_row(forum):
    forum.tag(forum.p["mine2"], forum.tags[1])  # now the user also used t1, which a1 and b1 carry
    assert names(forum, search(forum)) == ["a1", "a1", "a2", "b1", "b1"]


def test_search_never_returns_the_users_own_posts(forum):
    assert not {forum.p["mine1"], forum.p["mine2"]} & set(search(forum))


def test_search_samples_at_most_ten_rows_without_repeating_a_row(forum):
    for i in range(30):
        owner = forum.u["a"]
        post = forum.post(owner, forum.r[2])
        forum.tag(post, forum.tags[0])
    got = search(forum)
    assert len(got) == 10
    assert len(set(got)) == len(got)  # these rows have one hashtag each: no post repeats


def test_a_user_keeps_only_the_ten_hashtags_first_used(forum):
    """``hashtags`` is read with ``LIMIT 10`` and no ``ORDER BY``: the ids come in creation order (Q-25)."""
    heavy = forum.user("heavy")
    mine = [forum.post(heavy, forum.r[0]) for _ in range(12)]
    for index, post in enumerate(mine):
        forum.tag(post, forum.tags[index])
    target = forum.post(forum.u["b"], forum.r[1])
    late = forum.post(forum.u["b"], forum.r[1])
    forum.tag(
        target, forum.tags[11]
    )  # only the 12th hashtag: the user's 12th, out of the first ten
    forum.tag(late, forum.tags[9])
    got = search(forum, uid=heavy)
    assert late in got and target not in got


def test_window_and_edges(forum):
    assert names(forum, search(forum, visibility_rounds=0)) == [
        "a2"
    ]  # only the newest round counts
    assert search(forum, visibility_rounds=-100) == []
    assert search(forum, uid=forum.u["quiet"]) == []  # posts but no hashtags
    assert search(forum, uid=new_id()) == []  # unknown user


def test_unreadable_requests_fail_like_the_reference(forum):
    service = forum.services.recommendation_service
    for body in (
        {"visibility_rounds": 9},
        {"uid": "x", "visibility_rounds": 9},
        {"uid": forum.u["me"]},
        {"uid": forum.u["me"], "visibility_rounds": "x"},
    ):
        for method in (service.search, service.read_mentions):
            with pytest.raises(InvalidRequest) as error:
                method(body)
            assert error.value.status == 500


def mentions(forum, **body):
    body = {"uid": forum.u["me"], "visibility_rounds": 99, **body}
    return forum.services.recommendation_service.read_mentions(body)


def test_a_mention_is_returned_once_then_404(forum):
    forum.mention(forum.u["me"], forum.p["a1"], forum.r[1])
    assert mentions(forum) == [forum.p["a1"]]
    assert mentions(forum) == {"status": 404}


def test_mentions_are_drawn_at_random_and_all_come_out(forum):
    wanted = {forum.p["a1"], forum.p["b1"], forum.p["a2"]}
    for post in wanted:
        forum.mention(forum.u["me"], post, forum.r[2])
    forum.mention(
        forum.u["me"], forum.p["quiet"], forum.r[2], answered=1
    )  # answered: never comes out
    got = [mentions(forum)[0] for _ in range(3)]
    assert set(got) == wanted
    assert mentions(forum) == {"status": 404}


def test_a_mention_outside_the_window_or_of_somebody_else_is_ignored(forum):
    forum.mention(forum.u["me"], forum.p["a1"], forum.r[0])  # the oldest round
    forum.mention(forum.u["a"], forum.p["b1"], forum.r[2])
    assert mentions(forum, visibility_rounds=1) == {"status": 404}
    assert mentions(forum, visibility_rounds=-50) == {"status": 404}
    assert mentions(forum, uid=new_id()) == {"status": 404}
    assert mentions(forum, visibility_rounds=2) == [forum.p["a1"]]
