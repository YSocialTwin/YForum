"""Golden traces of the reference replayed against YForum for every route assigned to F3.

Each step is sent through ``tests/support/route_client.py``; status and body are compared modulo the declared id
mapping (tests/parity/golden_replay.md); every unexplained difference fails, every declared deviation
(tests/parity/deviations.md) must still differ.
"""

import tempfile

import pytest

from tests.support.golden_replay import (
    GROUPS,
    load_steps,
    replay_group,
    snapshot_differences,
    split_outcomes,
)
from tests.support.route_client import RouteClient

pytestmark = pytest.mark.integration


@pytest.fixture
def replayed():
    cache = {}

    def run(group):
        if group not in cache:
            with tempfile.TemporaryDirectory(prefix=group) as folder:
                client = RouteClient(folder)
                try:
                    outcomes = replay_group(group, client)
                    cache[group] = (outcomes, snapshot_differences(group, client))
                finally:
                    client.close()
        return cache[group]

    return run


@pytest.mark.parametrize("group", GROUPS)
def test_every_step_of_an_f3_route_matches_or_is_a_declared_deviation(group, replayed):
    outcomes, _ = replayed(group)
    unexpected, stale = split_outcomes(group, outcomes)
    report = [f"{o.name}: {o.path} expected {o.expected!r} got {o.got!r}" for o in unexpected]
    assert not unexpected, "unexplained differences:\n" + "\n".join(report)
    assert not stale, "declared deviations that no longer differ: " + ", ".join(
        o.name for o in stale
    )


@pytest.mark.parametrize("group", GROUPS)
def test_the_database_after_the_replay_matches_the_snapshot(group, replayed):
    _, problems = replayed(group)
    assert problems == []


@pytest.mark.parametrize("group", GROUPS)
def test_the_replay_covers_normal_and_edge_steps_of_f3_routes(group, replayed):
    outcomes, _ = replayed(group)
    played = [o for o in outcomes if o.outcome != "skipped"]
    assert played and {o.kind for o in played if not o.seed} <= {"normal", "edge"}
    assert len(played) + sum(1 for o in outcomes if o.outcome == "skipped") == len(
        load_steps(group)
    )
