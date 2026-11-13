"""The scheduler: who is active in a slot and which action a step performs."""

import random
from collections import Counter

import pytest

from tests.support.client_stub import make_agent
from YForum.YClient.scheduler import AgentScheduler, normalise_likelihood

pytestmark = pytest.mark.unit

HOURLY = {str(h): 0.02 for h in range(24)}


def test_the_number_of_active_agents_is_the_fraction_of_the_population_and_at_least_one():
    scheduler = AgentScheduler({"0": 0.025, "1": 0.0001}, {"post": 1})
    assert scheduler.expected_active(1000, 0) == 25
    assert scheduler.expected_active(100, 0) == 2
    assert scheduler.expected_active(100, 1) == 1  # at least one
    assert scheduler.expected_active(100, 7) == 1  # an hour without an entry


def test_active_agents_are_a_shuffled_sample_without_repetition():
    scheduler = AgentScheduler(HOURLY, {"post": 1})
    agents = [make_agent(str(i), f"a{i}") for i in range(500)]
    first = scheduler.sample_active(agents, 3, random.Random(1))
    assert len(first) == 10 and len({a.user_id for a in first}) == 10
    assert [a.user_id for a in first] != [
        a.user_id for a in scheduler.sample_active(agents, 3, random.Random(2))
    ]
    assert scheduler.sample_active([], 3, random.Random(1)) == []
    assert len(scheduler.sample_active(agents[:3], 3, random.Random(1))) == 1


def test_likelihoods_are_normalised_and_share_is_off_unless_enabled():
    raw = {"post": 0.2, "comment": 0.5, "read": 0.2, "share": 0.1}
    off = normalise_likelihood(raw)
    assert (
        off["SHARE"] == 0.0
        and abs(sum(off.values()) - 1) < 1e-9
        and off["COMMENT"] == pytest.approx(0.5 / 0.9)
    )
    on = normalise_likelihood(raw, share_enabled=True)
    assert on["SHARE"] == pytest.approx(0.1) and abs(sum(on.values()) - 1) < 1e-9
    assert normalise_likelihood({"post": 0, "share": 1}) == {"NONE": 1.0}
    assert normalise_likelihood({}) == {"NONE": 1.0}


def test_a_step_has_two_weighted_draws_plus_none():
    scheduler = AgentScheduler(
        HOURLY, {"post": 0.2, "comment": 0.5, "read": 0.2, "search": 0.1, "cast": 0}
    )
    assert "CAST" not in scheduler.actions
    rng = random.Random(4)
    counts = Counter()
    for _ in range(6000):
        candidates = scheduler.candidates(rng)
        assert len(candidates) == 3 and candidates[2] == "NONE"
        counts.update(candidates[:2])
    assert counts["COMMENT"] / 12000 == pytest.approx(0.5, abs=0.02)
    assert counts["SEARCH"] / 12000 == pytest.approx(0.1, abs=0.02)


def test_the_action_is_one_of_the_three_candidates_with_equal_chance_and_news_means_share_link():
    rng = random.Random(5)
    counts = Counter(AgentScheduler.choose(["POST", "COMMENT", "NONE"], rng) for _ in range(6000))
    assert all(abs(counts[a] / 6000 - 1 / 3) < 0.03 for a in ("POST", "COMMENT", "NONE"))
    assert AgentScheduler.choose(["NEWS"], rng) == "SHARE_LINK"


def test_when_nothing_is_likely_the_only_candidates_are_none():
    scheduler = AgentScheduler(HOURLY, {"post": 0})
    assert scheduler.candidates(random.Random(1)) == ["NONE", "NONE", "NONE"]
