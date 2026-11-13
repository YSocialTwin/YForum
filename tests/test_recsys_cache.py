"""The optional Redis variant: a read-through cache of the recommender queries, off by default.

It runs against an in-memory client with the two calls it uses (``get``, ``set``). A real Redis is used too when
``YF_REDIS_URL`` points at one that answers; otherwise those tests are skipped.
"""

import logging
import os

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.repositories.redis_recsys import CachedRecsysRepository, make_redis_client
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


class MemoryClient:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value.encode("utf-8")


class BrokenClient:
    def get(self, key):
        raise ConnectionError("down")

    set = get


def real_client():
    url = os.environ.get("YF_REDIS_URL")
    client = make_redis_client(url) if url else None
    if client is None:
        pytest.skip("no Redis answers at YF_REDIS_URL")
    client.flushdb()
    return client


@pytest.fixture
def forum(sqlite_engine):
    f = MiniForum(sqlite_engine)
    r1, r2 = f.round(), f.round()
    me, a, b = f.user("me"), f.user("a"), f.user("b")
    f.follow(me, a)
    f.posts = [
        f.post(u, r, reactions=i) for i, (u, r) in enumerate([(a, r1), (b, r1), (a, r2), (b, r2)])
    ]
    f.u = dict(me=me, a=a, b=b)
    f.engine = sqlite_engine
    return f


def services(forum, **extra):
    return build_services(forum.engine, ServiceConfig(seed=3, extra=extra), logging.getLogger("t"))


MODES = (
    "rchrono",
    "rchrono_popularity",
    "rchrono_followers",
    "top",
    "hot",
    "most_commented",
    "common_user_interests",
)


def reads(forum, svc):
    out = []
    for mode in MODES:
        body = {
            "uid": forum.u["me"],
            "mode": mode,
            "limit": 3,
            "followers_ratio": 0.5,
            "visibility_rounds": 9,
        }
        out.append(svc.recommendation_service.read(body))
    return out


def test_the_cache_is_off_unless_configured(forum):
    assert not isinstance(services(forum).recsys_repo, CachedRecsysRepository)
    assert isinstance(
        services(forum, recsys_cache=MemoryClient()).recsys_repo, CachedRecsysRepository
    )


def test_cached_answers_equal_the_sql_ones_and_come_from_the_cache_the_second_time(forum):
    client = MemoryClient()
    plain, cached = services(forum), services(forum, recsys_cache=client)
    expected = reads(forum, plain)
    assert reads(forum, cached) == expected
    misses = cached.recsys_repo.misses
    assert misses > 0 and client.data
    assert reads(forum, cached) == expected
    assert cached.recsys_repo.hits > 0 and cached.recsys_repo.misses == misses


@pytest.mark.parametrize("change", ["post", "reaction", "follow"])
def test_a_write_that_changes_the_data_changes_the_answer(forum, change):
    cached = services(forum, recsys_cache=MemoryClient())
    before = reads(forum, cached)
    if change == "post":
        forum.post(forum.u["b"], forum.rounds[-1])
    elif change == "reaction":
        forum.react(forum.u["a"], forum.posts[0], "like")
    else:
        forum.follow(forum.u["me"], forum.u["b"])
    assert reads(forum, cached) == reads(forum, services(forum))
    assert reads(forum, cached) != before


def test_a_broken_cache_falls_back_to_sql(forum):
    assert reads(forum, services(forum, recsys_cache=BrokenClient())) == reads(
        forum, services(forum)
    )


def test_the_switches_of_the_sql_repository_pass_through(forum):
    cached = services(forum, recsys_cache=MemoryClient())
    cached.recsys_repo.legacy_round_ids = True
    assert cached.recsys_repo._inner.legacy_round_ids is True


def test_a_redis_url_that_does_not_answer_means_sql(forum):
    svc = services(forum, recsys_redis_url="redis://127.0.0.1:1/0")
    assert not isinstance(svc.recsys_repo, CachedRecsysRepository)


def test_with_a_real_redis(forum):
    client = real_client()
    cached = services(forum, recsys_cache=client)
    expected = reads(forum, services(forum))
    assert reads(forum, cached) == expected
    assert reads(forum, cached) == expected
    assert cached.recsys_repo.hits > 0


def test_performance_indexes_are_created_at_start_and_can_be_switched_off(forum, monkeypatch):
    """Q-28 / A-19: on by default (idempotent), off with the configuration or YFORUM_RECSYS_INDEXES=0."""
    from sqlalchemy import inspect

    from YForum.YServer.repositories.sql_recsys import PERFORMANCE_INDEXES

    wanted = {name for name, _, _ in PERFORMANCE_INDEXES}

    def have():
        inspector = inspect(forum.engine)
        return {i["name"] for t in inspector.get_table_names() for i in inspector.get_indexes(t)}

    plain = services(forum, recsys_indexes=False)
    assert not wanted & have()
    monkeypatch.setenv("YFORUM_RECSYS_INDEXES", "0")
    services(forum)
    assert not wanted & have()
    monkeypatch.delenv("YFORUM_RECSYS_INDEXES")
    before = reads(forum, plain)
    default = services(forum)  # the default configuration creates them
    assert wanted <= have()
    assert reads(forum, default) == before  # same lists with and without
    services(forum)  # idempotent
    assert wanted <= have()
    default.ensure_recsys_indexes()  # also after a database change
