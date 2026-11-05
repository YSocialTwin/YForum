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
