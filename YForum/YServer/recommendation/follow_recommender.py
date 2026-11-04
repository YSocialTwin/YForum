"""Follow suggestions (``/follow_suggestions``): who a user may want to follow, as probabilities.

Behavior of ``__follow_suggestions`` in YServerReddit ``routes/interaction_management.py``, reproduced including its
quirks:

* ``random`` draws ``n_neighbors`` users (the requester and pages included) with the same weight;
* ``preferential_attachment`` ranks accounts by their number of ``follow`` rows;
* ``common_neighbors``, ``jaccard`` and ``adamic_adar`` score the "second order" accounts: with ``first`` the accounts the
  user follows, a candidate is an account followed by an account that a first-order account follows, and its neighbors
  are the accounts it follows (the candidate may be the user itself or an account already followed: nothing removes them).
  Adamic-Adar weighs a shared neighbor by ``1 / log(number of follow rows of that neighbor)``: a neighbor with a single
  row weighs infinity and the candidate is dropped, one with none weighs ``-0.0``;
* every score is then multiplied by ``leaning_biased`` for candidates with the leaning of the user, and normalized.

An unknown mode answers ``{}``; an unknown user, or a number the reference cannot read, answers 500. The order of the keys
of the answer is the reference's (the client reads the dictionary in that order).
"""

import math
import random
from typing import Any, Dict, Set, Tuple

from YForum.YServer.recommendation.types import sql_limit
from YForum.YServer.services.errors import InvalidRequest

SQLITE_MAX = 2**63 - 1  # a ``LIMIT`` beyond it raises in the reference's driver (500)


def _inverse_log(rows: int) -> float:
    """``1 / numpy.log(rows)`` with numpy's answers at the edges (log 0 = -inf, log 1 = 0)."""
    if rows == 0:
        return -0.0
    if rows == 1:
        return math.inf
    return 1.0 / math.log(rows)


class FollowRecommender:
    MODES = (
        "random",
        "preferential_attachment",
        "common_neighbors",
        "jaccard",
        "adamic_adar",
    )

    def __init__(self, repo, rng: random.Random, logger=None):
        self.repo = repo
        self.rng = rng
        self.logger = logger

    # ------------------------------------------------------------------ graph

    def two_hops(self, user_id: str) -> Tuple[Set[str], Dict[str, Set[str]]]:
        """``(first-order accounts, candidate -> the accounts it follows)`` in the reference's order of candidates."""
        first_rows = self.repo.follow_edges([user_id])
        first = {follower for _, follower in first_rows}
        second_rows = self.repo.follow_edges(list(first))
        third_rows = self.repo.follow_edges(list({follower for _, follower in second_rows}))
        candidates: Dict[str, Set[str]] = {}
        for user, follower in third_rows:
            candidates.setdefault(user, set()).add(follower)
        return first, candidates

    # ------------------------------------------------------------------ modes

    def _random(self, n: int) -> Dict[str, float]:
        if n > SQLITE_MAX or n < -SQLITE_MAX - 1:
            raise InvalidRequest("n_neighbors out of range", 500)
        users = self.repo.user_ids_in_order()
        bound = sql_limit(n)
        chosen = users if bound is None else self.rng.sample(users, min(bound, len(users)))
        return {user: 1 / n for user in chosen}

    def _preferential(self, n: int) -> Dict[str, float]:
        if n > SQLITE_MAX or n < -SQLITE_MAX - 1:
            raise InvalidRequest("n_neighbors out of range", 500)
        res = dict(self.repo.top_followed(n))
        total = sum(res.values())
        return {k: v / total for k, v in res.items()}

    def _common_neighbors(self, user_id: str) -> Dict[str, float]:
        first, candidates = self.two_hops(user_id)
        res = {target: len(neighbors & first) for target, neighbors in candidates.items()}
        total = sum(res.values())
        return {k: v / total for k, v in res.items() if v > 0}

    def _jaccard(self, user_id: str) -> Dict[str, float]:
        first, candidates = self.two_hops(user_id)
        res = {c: len(first & n) / len(first | n) for c, n in candidates.items()}
        total = sum(res.values())
        return {k: v / total for k, v in res.items() if v > 0}

    def _adamic_adar(self, user_id: str) -> Dict[str, float]:
        first, candidates = self.two_hops(user_id)
        shared = {target: neighbors & first for target, neighbors in candidates.items()}
        every = {n for common in shared.values() for n in common}
        rows = self.repo.follow_row_counts(list(every))
        res = {
            target: sum([_inverse_log(rows.get(n, 0)) for n in common])
            for target, common in shared.items()
        }
        total = sum([v for v in res.values() if v != math.inf])
        return {k: v / total for k, v in res.items() if v > 0 and v != math.inf}

    # ------------------------------------------------------------------ entry

    def suggest(
        self, mode: Any, user_id: str, n_neighbors: int, leaning_biased: int
    ) -> Dict[str, float]:
        res: Dict[str, float] = {}
        if mode == "random":
            res = self._random(n_neighbors)
        elif mode == "preferential_attachment":
            res = self._preferential(n_neighbors)
        elif mode == "common_neighbors":
            res = self._common_neighbors(user_id)
        elif mode == "jaccard":
            res = self._jaccard(user_id)
        elif mode == "adamic_adar":
            res = self._adamic_adar(user_id)

        leanings = self.repo.user_leanings([user_id, *res.keys()])
        if user_id not in leanings:
            raise InvalidRequest("unknown user", 500)
        source = leanings[user_id]
        for user in res:
            if user not in leanings:
                raise InvalidRequest("a suggested account is not a user", 500)
            if leanings[user] == source:
                res[user] = res[user] * leaning_biased
        total = sum(res.values())
        return {k: v / total for k, v in res.items() if v > 0}
