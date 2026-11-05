"""Weighted choice of the single topic of a post: proportional to ``count``, never a topic without interactions."""

import random
from collections import Counter

import numpy as np
import pytest

from YForum.YClient.topic_sampling import pick_topic_index
from YForum.YClient.topic_sampling_random import pick_topic_index as pick_random

pytestmark = pytest.mark.unit

DATA = [{"count": 6}, {"count": 3}, {"count": 1}, {"count": 0}]


def test_frequencies_follow_the_counts_with_the_numpy_sampler():
    rng = np.random.RandomState(7)
    drawn = Counter(pick_topic_index(DATA, rng) for _ in range(20000))
    assert drawn[3] == 0  # a topic without interactions in the window is never chosen
    for index, expected in ((0, 0.6), (1, 0.3), (2, 0.1)):
        assert abs(drawn[index] / 20000 - expected) < 0.02


def test_frequencies_follow_the_counts_with_the_random_sampler():
    rng = random.Random(7)
    drawn = Counter(pick_random(DATA, rng) for _ in range(20000))
    assert drawn[3] == 0
    for index, expected in ((0, 0.6), (1, 0.3), (2, 0.1)):
        assert abs(drawn[index] / 20000 - expected) < 0.02


@pytest.mark.parametrize(
    "sampler,rng", [(pick_topic_index, np.random.RandomState(1)), (pick_random, random.Random(1))]
)
def test_edge_cases_are_the_same_in_both_samplers(sampler, rng):
    assert sampler([], rng) is None
    assert sampler([{"count": 0}], rng) is None
    assert sampler([{"count": -3}, {"count": 0}], rng) is None
    assert sampler([{"count": 5}], rng) == 0
    uniform = {sampler([{}, {}, {}], rng) for _ in range(200)}  # no ``count`` at all: uniform
    assert uniform == {0, 1, 2}


def test_a_seeded_global_numpy_stream_repeats_the_draw():
    np.random.seed(11)
    first = [pick_topic_index(DATA) for _ in range(30)]
    np.random.seed(11)
    assert [pick_topic_index(DATA) for _ in range(30)] == first
