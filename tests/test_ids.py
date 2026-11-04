"""D-1: identifiers are UUID strings, deterministic for a seed and epoch.

Ported from YDating/tests/test_ids.py (same contract; the agent-id helper arrives with the population, F5).
"""

import uuid

import pytest

from YForum import ids

pytestmark = pytest.mark.unit


def _stream(seed, epoch, n=50):
    ids.configure(seed, epoch)
    return [ids.new_id() for _ in range(n)]


def test_ids_are_uuid_strings():
    ids.configure(1, 0)
    value = ids.new_id()
    assert isinstance(value, str) and str(uuid.UUID(value)) == value


def test_same_seed_and_epoch_give_the_same_stream_without_repeats():
    first = _stream(7, 0)
    assert first == _stream(7, 0)
    assert len(set(first)) == len(first)


def test_other_seed_or_epoch_gives_other_ids():
    base = _stream(7, 0)
    assert set(base).isdisjoint(_stream(8, 0))
    assert set(base).isdisjoint(_stream(7, 5))  # a resumed run cannot reuse stored ids
