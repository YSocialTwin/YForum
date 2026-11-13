"""scripts/f13_campaign.py: the equivalence criteria on synthetic data (no run, no reference needed)."""

import importlib.util
import random

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.unit


def load():
    spec = importlib.util.spec_from_file_location(
        "f13_campaign", REPO_ROOT / "scripts" / "f13_campaign.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runs(seed_base, shift=0.0, n=20):
    rng = random.Random(seed_base)
    out = {}
    for s in range(1, n + 1):
        row = {
            "totals.posts": 100 + shift + rng.gauss(0, 5),
            "per_day.comments[0]": 50 + shift + rng.gauss(0, 4),
        }
        for i in range(24):
            row[f"per_slot.posts[{i}]"] = 4 + rng.random()
        out[s] = row
    return out


def test_same_distribution_meets_both_criteria():
    module = load()
    verdict = module.compare(runs(1), runs(2))
    assert verdict["metrics_compared"] == 2
    assert verdict["b_met"]
    assert len(verdict["seeds"]) == 20


def test_a_large_shift_fails_both_criteria():
    module = load()
    verdict = module.compare(runs(1), runs(2, shift=40))
    assert not verdict["a_met"]
    assert not verdict["b_met"]
    assert {r["metric"] for r in verdict["a_fail"]} == {"totals.posts", "per_day.comments[0]"}


def test_only_the_seeds_present_on_both_sides_are_compared():
    module = load()
    ref, yf = runs(1), runs(2)
    del yf[20]
    assert module.compare(ref, yf)["seeds"] == list(range(1, 20))
