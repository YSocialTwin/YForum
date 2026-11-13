"""``top``, ``hot``, ``most_commented`` and ``rchrono_comments``: threads ranked over a pool of the newest candidates.

Ported from the golden traces of ``s20_content`` (steps ``read top``, ``read hot``, ``read most_commented``,
``read rchrono_comments``, ``read hot custom decay and longtail params``, ``read hot invalid tuning falls back to defaults``,
``read edge: limit 1 top``).
"""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.recommendation.hot_rank import (
    hot_base_score,
    hot_longtail_boost,
    hot_stable_uniform_0_1,
)
from YForum.YServer.recommendation.params import parse_hot_params
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    """Threads t1..t4 (net votes 2, 0, 3, 0; comments 1, 3, 0, 2) over rounds 1..3; a is the viewer and follows b."""
    f = MiniForum(sqlite_engine)
    r1, r2, r3 = f.round(), f.round(), f.round()
    a, b, c = f.user("a"), f.user("b"), f.user("c")
    f.follow(a, b)
    own = f.post(a, r2)
    t1 = f.post(b, r1)
    t2 = f.post(c, r2)
    t3 = f.post(b, r3)
    t4 = f.post(c, r3)
    for user, thread in ((a, t1), (c, t1), (a, t3), (b, t3), (c, t3), (a, t2)):
        f.react(user, thread, "like", r3)
    f.react(b, t2, "dislike", r3)
    f.react(a, t1, "laugh", r3)  # not a vote
    f.react(a, own, "like", r3)
    f.post(c, r1, parent=t1)
    c1, c2 = f.post(b, r2, parent=t2), f.post(a, r2, parent=t2)
    f.post(c, r3, parent=c1)
    f.post(b, r3, parent=t4)
    f.post(a, r3, parent=t4)
    f.react(a, c2, "like", r3)  # votes on comments do not count: only threads are candidates
    f.own = own
    f.u = dict(a=a, b=b, c=c)
    f.t = dict(t1=t1, t2=t2, t3=t3, t4=t4)
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def read(forum, mode, **body):
    body = {"mode": mode, "uid": forum.u["a"], "visibility_rounds": 9, "limit": 10, **body}
    return forum.services.recommendation_service.read(body)


def names(forum, ids):
    back = {v: k for k, v in forum.t.items()}
    return [back[i] for i in ids]


def test_top_is_net_votes_with_ties_newest_first(forum):
    """t3 (3), t1 (2), then t4 and t2 with 0 net votes: the newest (t4) first."""
    assert names(forum, read(forum, "top")) == ["t3", "t1", "t4", "t2"]


def test_top_slices_like_python(forum):
    assert names(forum, read(forum, "top", limit=1)) == ["t3"]
    assert names(forum, read(forum, "top", limit=0)) == []
    assert names(forum, read(forum, "top", limit=-1)) == [
        "t3",
        "t1",
        "t4",
    ]  # ranked[:-1], not unbounded


def test_the_users_own_threads_and_comments_are_not_candidates(forum):
    got = read(forum, "top", limit=99)
    assert len(got) == 4 and forum.own not in got


def test_most_commented_counts_all_the_comments_of_the_thread(forum):
    """t2 has 3 comments (one a comment of a comment), t4 has 2, t1 has 1, t3 none."""
    assert names(forum, read(forum, "most_commented")) == ["t2", "t4", "t1", "t3"]


def test_rchrono_comments_fills_the_follower_quota_first(forum):
    """a follows b (threads t1, t3): ranked by comments they are t1, t3; the other quota takes the rest by comments."""
    got = read(forum, "rchrono_comments", limit=4, followers_ratio=0.5)
    assert names(forum, got) == ["t1", "t3", "t2", "t4"]
    assert names(forum, read(forum, "rchrono_comments", limit=4)) == ["t1", "t3"]
    assert names(forum, read(forum, "rchrono_comments", limit=4, followers_ratio=0)) == [
        "t2",
        "t4",
        "t1",
        "t3",
    ]


def test_hot_without_jitter_weighs_recency_by_the_round_decay(forum):
    """Score ``sign * log10(|net| + 1) + round / decay``: with decay 1 recency beats votes (t4 over t2 over t1)."""
    got = read(
        forum,
        "hot",
        round_decay=1,
        hot_longtail_j1=0,
        hot_longtail_j2=0,
    )
    assert names(forum, got) == ["t3", "t4", "t2", "t1"]
    default_decay = read(forum, "hot", hot_longtail_j1=0, hot_longtail_j2=0)
    assert names(forum, default_decay) == ["t3", "t1", "t4", "t2"]


def test_hot_is_deterministic_for_a_viewer_and_a_round(forum):
    assert read(forum, "hot") == read(forum, "hot")


def test_the_hot_jitter_is_a_hash_of_viewer_round_and_post_numbers():
    """The reference hashes integers; YForum hashes ``seq`` (same numbers in a converted database)."""
    first = hot_stable_uniform_0_1(3, 7, 12)
    assert 0 <= first < 1 and first == hot_stable_uniform_0_1(3, 7, 12)
    assert first != hot_stable_uniform_0_1(4, 7, 12)
    assert hot_base_score(0, 24, round_decay=12.0) == 2.0
    assert hot_base_score(-9, 0) == -1.0
    assert hot_longtail_boost(1, 1, u01=0.5) == 0.5 * 0.45  # few votes: j1
    assert hot_longtail_boost(3, 3, u01=0.5) == 0.5 * 0.20  # up to the second threshold: j2
    assert hot_longtail_boost(5, 5, u01=0.5) == 0.0


def test_invalid_hot_tuning_falls_back_to_the_defaults():
    """Golden ``read hot invalid tuning falls back to defaults``."""
    tuning = parse_hot_params(
        {
            "hot_longtail_j1": -1,
            "hot_longtail_j2": "y",
            "hot_vote_thresh1": -4,
            "hot_vote_thresh2": "x",
            "round_decay": -1,
        }
    )
    assert (tuning.round_decay, tuning.vote_thresh1, tuning.vote_thresh2) == (12.0, 3, 8)
    assert (tuning.j1, tuning.j2) == (0.45, 0.20)
    custom = parse_hot_params({"hot_vote_thresh1": 5, "hot_vote_thresh2": 2})
    assert (custom.vote_thresh1, custom.vote_thresh2) == (5, 8)  # thresh2 below thresh1 -> default


def test_the_candidate_pool_is_capped_and_newest_first(forum, monkeypatch):
    """Only the newest ``min(4000, max(12 * limit, 400))`` threads are ranked; a smaller cap changes the answer."""
    from YForum.YServer.recommendation import params

    monkeypatch.setattr(params, "CANDIDATE_FLOOR", 1)
    monkeypatch.setattr(params, "CANDIDATE_FACTOR", 1)
    assert names(forum, read(forum, "top", limit=2)) == [
        "t3",
        "t4",
    ]  # pool = the two newest threads
