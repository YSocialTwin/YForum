# Provenance: written on the shape of the reference ``y_client/topic_sampling.py`` (commit 7339e56), with ``random.Random`` in place of numpy.
# Changes: same rule (proportional to ``count``, uniform without counts, ``None`` when empty or all zero) drawn from the stream of the step (``random.Random``) for the rule-based agents of F5; the language-model agents use the copy ``topic_sampling.py`` (numpy, as the reference)
"""Frequency-weighted choice of the single topic of a post (the rule of the reference client)."""

import random
from typing import Any, Dict, List, Optional


def pick_topic_index(
    data: List[Dict[str, Any]], rng: Optional[random.Random] = None
) -> Optional[int]:
    """Index of one topic in ``data`` (the answer of ``/get_user_interests``), or ``None`` when there is none.

    The probability is proportional to ``count``; topics without any interaction in the window are never chosen. An
    answer without ``count`` gives a uniform choice.
    """
    if not data:
        return None
    rng = rng or random
    if all("count" not in item for item in data):
        return rng.randrange(len(data))
    weights = [max(float(item.get("count") or 0), 0.0) for item in data]
    if sum(weights) <= 0:
        return None
    return rng.choices(range(len(data)), weights=weights, k=1)[0]
