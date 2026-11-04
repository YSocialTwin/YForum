# Provenance: adapted from YServerReddit y_server/routes/content_management.py (commit efc237a).
# Changes: only the hot-ranking formulas and their defaults (``_hot_stable_uniform_0_1``, ``_hot_base_score``, ``_hot_longtail_boost``, ``_HOT_LONGTAIL_*``); the names lose the leading underscore and the module docstring is new; the formulas are unchanged.
"""Formulas of the ``hot`` mode of ``/read`` (Reddit-style score and the long-tail jitter).

Kept identical to the reference in behavior: ``hot_base_score`` is ``sign(net) * log10(|net| + 1) + round / round_decay``
and the long-tail boost is a deterministic pseudo-random jitter derived from a hash of the viewer, the current round and
the post. The ids that feed the hash are integers: YForum passes the ``seq`` of the user, of the round and of the post
(the number the reference used as id, Q-2), so a converted database ranks like the reference.
"""

import hashlib
import math

HOT_LONGTAIL_VOTE_THRESH1 = 3
HOT_LONGTAIL_VOTE_THRESH2 = 8
HOT_LONGTAIL_J1 = 0.45
HOT_LONGTAIL_J2 = 0.20


def hot_stable_uniform_0_1(*parts: object, salt: str = "forum-hot-longtail-v2") -> float:
    """Deterministic pseudo-random uniform in [0, 1)."""
    key = salt + "|" + "|".join(str(p) for p in parts)
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    x = int.from_bytes(digest[:8], "big", signed=False)
    return x / float(2**64)


def hot_base_score(net_score: int, post_round: int, *, round_decay: float = 12.0) -> float:
    if net_score > 0:
        sign = 1.0
    elif net_score < 0:
        sign = -1.0
    else:
        sign = 0.0
    # Reddit-style: the sign applies to the vote term only; recency is always added, so
    # new posts without votes still rank by age instead of falling below any upvoted post.
    return sign * math.log10(abs(int(net_score)) + 1.0) + (float(post_round) / float(round_decay))


def hot_longtail_boost(
    likes: int,
    dislikes: int,
    *,
    u01: float,
    vote_thresh1: int = HOT_LONGTAIL_VOTE_THRESH1,
    vote_thresh2: int = HOT_LONGTAIL_VOTE_THRESH2,
    j1: float = HOT_LONGTAIL_J1,
    j2: float = HOT_LONGTAIL_J2,
) -> float:
    total_votes = int(likes) + int(dislikes)
    if total_votes <= int(vote_thresh1):
        return float(u01) * float(j1)
    if total_votes <= int(vote_thresh2):
        return float(u01) * float(j2)
    return 0.0
