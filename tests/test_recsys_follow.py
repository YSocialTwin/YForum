"""``/follow_suggestions``: the five modes, the leaning bias, normalization and the reference's failures.

Ported from the golden traces of ``s30_misc`` (steps ``suggest ...``). Graph (``x -> y``: x follows y), all users left
leaning except ``e``::

    a -> b, c      b -> d, e      c -> d      d -> b, x      e -> b, c
"""

import logging
import math

import pytest

from tests.support.mini_forum import MiniForum
from YForum.ids import new_id
from YForum.YServer.recommendation.follow_recommender import _inverse_log
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def forum(sqlite_engine):
    f = MiniForum(sqlite_engine)
    f.round()
    u = {n: f.user(n, leaning="right" if n == "e" else "left") for n in "abcdex"}
    for src, dst in ("ab", "ac", "bd", "be", "cd", "db", "dx", "eb", "ec"):
        f.follow(u[src], u[dst])
    f.u = u
    f.services = build_services(sqlite_engine, ServiceConfig(seed=1), logging.getLogger("t"))
    return f


def suggest(forum, mode, who="a", n=5, bias=1, **extra):
    body = {
        "user_id": forum.u[who],
        "mode": mode,
        "n_neighbors": n,
        "leaning_biased": bias,
        **extra,
    }
    got = forum.services.recommendation_service.follow_suggestions(body)
    back = {v: k for k, v in forum.u.items()}
    return {back[k]: v for k, v in got.items()}


def close(got, want):
    assert list(got) == list(want)
    for key in want:
        assert math.isclose(got[key], want[key], rel_tol=1e-12)


def test_common_neighbors_counts_shared_followed_accounts(forum):
    close(suggest(forum, "common_neighbors"), {"d": 1 / 3, "e": 2 / 3})


def test_jaccard_divides_by_the_union_and_ignores_unfollow_rows(forum):
    forum.follow(forum.u["d"], forum.u["a"], "unfollow")  # not a neighbor
    close(suggest(forum, "jaccard"), {"d": 0.25, "e": 0.75})


def test_adamic_adar_drops_candidates_sharing_a_neighbor_with_one_row(forum):
    """``c`` has a single follow row (to ``d``): weight 1 / log(1) is infinite, so ``e`` (who follows ``c``) is dropped."""
    close(suggest(forum, "adamic_adar"), {"d": 1.0})


def test_the_leaning_bias_multiplies_the_users_with_the_same_leaning(forum):
    close(suggest(forum, "common_neighbors", bias=3), {"d": 0.6, "e": 0.4})
    close(suggest(forum, "common_neighbors", bias=0), {"e": 1.0})


def test_preferential_attachment_ranks_by_follow_rows_ties_newest_first(forum):
    """b has 3 rows, c and d 2 each (the newer ``d`` comes first), then e and x 1."""
    close(suggest(forum, "preferential_attachment", n=2), {"b": 0.6, "d": 0.4})
    assert list(suggest(forum, "preferential_attachment", n=4)) == ["b", "d", "c", "x"]


def test_random_gives_equal_weights_and_the_requested_number_of_users(forum):
    got = suggest(forum, "random", n=4)
    assert len(got) == 4 and math.isclose(sum(got.values()), 1.0)
    everybody = suggest(forum, "random", n=1000, bias=3)
    assert len(everybody) == 6
    assert math.isclose(everybody["a"], 3 / 16) and math.isclose(everybody["e"], 1 / 16)
    assert suggest(forum, "random", n=0) == {}


def test_no_mode_is_random_and_an_unknown_mode_is_empty(forum):
    body = {"user_id": forum.u["a"], "n_neighbors": 1000, "leaning_biased": 1}
    assert len(forum.services.recommendation_service.follow_suggestions(body)) == 6
    assert suggest(forum, "nonsense") == {}
    assert suggest(forum, "common_neighbors", who="x") == {}  # nobody to start from


def test_failures_are_500(forum):
    service = forum.services.recommendation_service
    ok = {"user_id": forum.u["a"], "mode": "jaccard", "n_neighbors": 5, "leaning_biased": 1}
    for change in (
        {"user_id": None},
        {"user_id": "5"},
        {"user_id": new_id()},  # unknown user, whatever the mode
        {"n_neighbors": "many"},
        {"n_neighbors": None},
        {"leaning_biased": None},
    ):
        with pytest.raises(InvalidRequest) as error:
            service.follow_suggestions({**ok, **change})
        assert error.value.status == 500
    with pytest.raises(InvalidRequest):
        service.follow_suggestions({k: v for k, v in ok.items() if k != "leaning_biased"})


def test_inverse_log_edges_are_numpys():
    assert _inverse_log(0) == 0 and math.copysign(1, _inverse_log(0)) == -1
    assert _inverse_log(1) == math.inf
    assert math.isclose(_inverse_log(10), 1 / math.log(10))
