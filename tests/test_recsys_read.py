"""``/read``: reading of the body, visibility window, exclusion of the user's own posts, ``default``, ``rchrono`` and
``rchrono_popularity``, and the row ``/read`` leaves in ``recommendations``.

Ported from the golden traces of ``s20_content`` (the ``read`` steps named in each test); the comparison with the reference
on large data is ``tests/test_recsys_differential.py``.
"""

import logging

import pytest
from sqlalchemy import text

from tests.support.mini_forum import MiniForum
from YForum.ids import new_id
from YForum.YServer.recommendation.params import parse_read_request
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    """Users a, b, c over three rounds; posts p1 (a, round 1) ... p6 (a again, round 3) in this creation order."""
    f = MiniForum(sqlite_engine)
    r1, r2, r3 = f.round(), f.round(), f.round()
    a, b, c = f.user("a"), f.user("b"), f.user("c")
    posts = [
        f.post(b, r1),
        f.post(c, r1),
        f.post(a, r2),
        f.post(b, r2, reactions=3),
        f.post(c, r3, reactions=3),
        f.post(a, r3),
    ]
    f.ids = dict(a=a, b=b, c=c, posts=posts, rounds=[r1, r2, r3])
    f.services = build_services(sqlite_engine, ServiceConfig(seed=5), logging.getLogger("t"))
    return f


def read(forum, **body):
    return forum.services.recommendation_service.read(body)


def test_the_body_is_read_like_the_reference():
    uid = new_id()
    request = parse_read_request(
        {
            "limit": "7",
            "mode": "rchrono",
            "visibility_rounds": "3",
            "uid": uid,
            "followers_ratio": "0.5",
        }
    )
    assert (request.limit, request.visibility_rounds, request.uid) == (7, 3, uid)
    assert (request.follower_limit, request.additional_limit) == (3, 4)  # int(7 * 0.5), the rest
    assert request.candidate_limit == 400


@pytest.mark.parametrize(
    "limit, ratio, expect",
    [
        ("abc", None, (10, 1, 10, 0)),  # unreadable limit -> 10, missing ratio -> 1
        (None, "x", (10, 1, 10, 0)),
        (4, 0, (4, 0.0, 0, 4)),
        (4, 1.5, (4, 1.5, 4, 0)),
        (4, -0.5, (4, -0.5, -2, 6)),  # a negative quota is a negative SQL limit: unbounded
        (0, 0.5, (0, 0.5, 0, 0)),
    ],
)
def test_limit_and_quota_fall_back_and_truncate_like_the_reference(limit, ratio, expect):
    body = {"mode": "rchrono", "visibility_rounds": 5}
    if limit is not None:
        body["limit"] = limit
    if ratio is not None:
        body["followers_ratio"] = ratio
    request = parse_read_request(body)
    got = (
        request.limit,
        request.followers_ratio,
        request.follower_limit,
        request.additional_limit,
    )
    assert got == expect


@pytest.mark.parametrize(
    "body",
    [
        {"limit": 3, "visibility_rounds": 5},  # golden: "missing mode -> reference 500"
        {"mode": "rchrono"},  # "missing visibility_rounds"
        {"mode": "rchrono", "visibility_rounds": "many"},  # "visibility_rounds non-numeric"
        {"mode": "rchrono", "visibility_rounds": None},
        [1, 2],  # "body not json" ends in a body that is not an object
    ],
)
def test_a_body_the_reference_cannot_read_is_a_500(body):
    with pytest.raises(InvalidRequest) as error:
        parse_read_request(body)
    assert error.value.status == 500


def test_an_unusable_user_id_means_no_user_and_the_legacy_article_key_counts():
    request = parse_read_request(
        {"mode": "top", "visibility_rounds": 1, "uid": "abc", "article": True}
    )
    assert request.uid is None and request.articles is True
    assert parse_read_request({"mode": "top", "visibility_rounds": 1, "uid": 3}).uid is None


def test_rchrono_is_newest_first_by_seq_and_leaves_out_the_users_own_posts(forum):
    """Golden ``read rchrono``: newest first; the UUIDs carry no order, so only ``seq`` can produce it."""
    p = forum.ids["posts"]
    assert read(forum, mode="rchrono", uid=forum.ids["a"], limit=10, visibility_rounds=9) == [
        p[4],
        p[3],
        p[1],
        p[0],
    ]
    assert read(forum, mode="rchrono", uid=forum.ids["a"], limit=2, visibility_rounds=9) == [
        p[4],
        p[3],
    ]


def test_the_window_counts_rounds_by_number(forum):
    """Golden ``read edge: visibility 0`` and ``visibility negative``: the window is ``rounds.seq >= current - n``."""
    p = forum.ids["posts"]
    b = forum.ids["b"]
    assert read(forum, mode="rchrono", uid=b, limit=10, visibility_rounds=0) == [p[5], p[4]]
    assert read(forum, mode="rchrono", uid=b, limit=10, visibility_rounds=1) == [
        p[5],
        p[4],
        p[2],
    ]
    assert read(forum, mode="rchrono", uid=b, limit=10, visibility_rounds=-100) == []


def test_limit_zero_is_empty_and_a_negative_limit_is_unbounded(forum):
    """Golden ``limit 0`` and ``limit -1 (SQLite: unbounded)``."""
    kw = dict(mode="rchrono", uid=forum.ids["a"], visibility_rounds=9)
    assert read(forum, limit=0, **kw) == []
    assert len(read(forum, limit=-1, **kw)) == 4


def test_popularity_orders_by_reactions_then_newest(forum):
    p = forum.ids["posts"]
    got = read(forum, mode="rchrono_popularity", uid=forum.ids["a"], limit=10, visibility_rounds=9)
    assert got == [p[4], p[3], p[1], p[0]]  # 3, 3 (newest first), then 0, 0 (newest first)


def test_default_is_a_seeded_random_sample_of_the_candidates(forum):
    a = forum.ids["a"]
    first = read(forum, mode="default", uid=a, limit=3, visibility_rounds=9)
    assert len(first) == 3 and len(set(first)) == 3
    own = {forum.ids["posts"][2], forum.ids["posts"][5]}
    assert not set(first) & own
    again = build_services(forum.engine, ServiceConfig(seed=5), logging.getLogger("t"))
    assert (
        again.recommendation_service.read(dict(mode="default", uid=a, limit=3, visibility_rounds=9))
        == first
    )
    assert len(read(forum, mode="default", uid=a, limit=99, visibility_rounds=9)) == 4
    assert read(forum, mode="default", uid=a, limit=0, visibility_rounds=9) == []


def sparse_forum(sqlite_engine, posts=60, passing=3):
    """Many posts, few of which pass the window (the last round): the probing sample must find them or fall back."""
    f = MiniForum(sqlite_engine)
    old, new = f.round(), f.round()
    me, other = f.user("me"), f.user("other")
    older = [f.post(other, old) for _ in range(posts)]
    newer = [f.post(other, new) for _ in range(passing)]
    f.ids = dict(me=me, older=older, newer=newer)
    f.services = build_services(sqlite_engine, ServiceConfig(seed=2), logging.getLogger("t"))
    return f


def test_default_finds_the_few_posts_that_pass_a_narrow_window(sqlite_engine):
    f = sparse_forum(sqlite_engine)
    got = read(
        f, mode="default", uid=f.ids["me"], limit=5, visibility_rounds=0
    )  # only the newest round
    assert sorted(got) == sorted(f.ids["newer"])


def test_default_draws_every_candidate_with_the_same_chance(sqlite_engine):
    f = sparse_forum(sqlite_engine, posts=20, passing=20)
    counts = {}
    for _ in range(400):
        (one,) = read(f, mode="default", uid=f.ids["me"], limit=1, visibility_rounds=9)
        counts[one] = counts.get(one, 0) + 1
    assert (
        len(counts) == 40
    )  # 400 draws over 40 posts: each is drawn at least once with near certainty
    assert max(counts.values()) <= 30


def test_a_large_sample_reads_every_candidate_and_gives_the_same_kind_of_answer(
    sqlite_engine, monkeypatch
):
    from YForum.YServer.repositories import sql_recsys

    f = sparse_forum(sqlite_engine, posts=30, passing=5)
    monkeypatch.setattr(sql_recsys.SQLRecsysRepository, "SAMPLE_PROBES", 3)
    got = read(f, mode="default", uid=f.ids["me"], limit=10, visibility_rounds=9)
    assert (
        len(got) == 10 and len(set(got)) == 10 and set(got) <= set(f.ids["older"] + f.ids["newer"])
    )
    assert len(read(f, mode="default", uid=f.ids["me"], limit=-1, visibility_rounds=9)) == 35


def test_an_unknown_mode_behaves_like_default(forum):
    """Golden ``unknown mode ... falls to random branch``, ``mode case sensitive (RCHRONO is unknown)``."""
    for name in ("no_such_mode", "", "RCHRONO", ["rchrono"]):
        got = read(forum, mode=name, uid=forum.ids["a"], limit=99, visibility_rounds=9)
        assert sorted(got) == sorted(
            read(forum, mode="rchrono", uid=forum.ids["a"], limit=99, visibility_rounds=9)
        )


def recorded(forum):
    with forum.engine.connect() as conn:
        return conn.execute(text("SELECT user_id, post_ids, round FROM recommendations")).all()


def test_the_answer_is_recorded_in_recommendations_when_it_is_not_empty(forum):
    p = forum.ids["posts"]
    read(forum, mode="rchrono", uid=forum.ids["a"], limit=2, visibility_rounds=9)
    read(
        forum, mode="rchrono", uid=forum.ids["a"], limit=2, visibility_rounds=-100
    )  # empty: no row
    assert recorded(forum) == [(forum.ids["a"], f"{p[4]}|{p[3]}", forum.ids["rounds"][2])]


def test_an_unknown_user_is_served_but_no_row_is_written(forum):
    """Golden ``unknown uid rchrono (nothing excluded)``; the row is not written (DV-3, the table references users)."""
    got = read(forum, mode="rchrono", uid=new_id(), limit=3, visibility_rounds=9)
    assert got == forum.ids["posts"][::-1][:3]
    assert recorded(forum) == []


def test_without_a_user_a_non_empty_answer_fails_like_the_reference(forum):
    """Golden ``uid null rchrono`` -> 500 (the insert into recommendations violates NOT NULL); an empty answer is fine."""
    with pytest.raises(InvalidRequest) as error:
        read(forum, mode="rchrono", uid=None, limit=3, visibility_rounds=9)
    assert error.value.status == 500
    assert read(forum, mode="rchrono", uid=None, limit=3, visibility_rounds=-100) == []


def test_no_round_is_a_500(sqlite_engine):
    services = build_services(sqlite_engine, ServiceConfig(), logging.getLogger("t"))
    with pytest.raises(InvalidRequest):
        services.recommendation_service.read({"mode": "rchrono", "visibility_rounds": 5})
