"""Differential harness of F4: the same data in the reference and in YForum, the answers compared one by one.

* ``ReferenceBackend`` writes a dataset (``tests/support/synth_forum.py``) into a private copy of the reference's clean
  database and serves it with the real reference server in a subprocess (``tools/ref_oracle_worker.py``, the Flask test
  client); the answers are the oracle.
* ``YForumBackend`` converts the same file with ``YForum/utils/legacy_convert.py`` into a YForum database whose ids are
  UUIDs that carry no order (a keyed hash of table and old id), so only ``seq`` can reproduce the reference's id order,
  and calls the recommendation service in process.
* ``compare_*`` implement the comparison rules (exact lists, random parts by membership and size) and ``Report`` counts
  comparisons and differences per mode and dataset.

Nothing here is written to the repository: the databases live in the temporary folder the caller gives.
"""

import json
import os
import statistics
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from tests.support.synth_forum import Dataset, write_reference_db
from YForum.utils.init_db import create_database_engine
from YForum.utils.legacy_convert import convert
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

ROOT = Path(__file__).resolve().parents[2]

READ_MODES = (
    "default",
    "rchrono",
    "rchrono_popularity",
    "rchrono_followers",
    "rchrono_followers_popularity",
    "top",
    "hot",
    "most_commented",
    "rchrono_comments",
    "common_interests",
    "common_user_interests",
    "similar_users_react",
    "similar_users_posts",
)
FOLLOW_MODES = (
    "common_neighbors",
    "jaccard",
    "adamic_adar",
    "preferential_attachment",
    "random",
)
ID_FIELDS = {"uid": "user_mgmt", "user_id": "user_mgmt"}
NAMESPACE = uuid.UUID("7d0b4e0a-52a9-4a7c-9d0e-6a3c1f0a9a11")


def reference_root() -> Path:
    return Path(os.environ.get("YFORUM_REF_ROOT") or ROOT.parent) / "YServerReddit"


class ReferenceBackend:
    """The reference server on a private database file."""

    def __init__(self, dataset: Dataset, workdir: Path, root: Optional[Path] = None):
        self.root = Path(root) if root else reference_root()
        self.workdir = Path(workdir)
        self.database = write_reference_db(dataset, self.root, self.workdir / "reference.db")

    def run(
        self, requests: List[dict], sqlite_random_seed: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Answers of the reference to ``requests`` in order: ``{"status", "body", "ms"}``."""
        source = self.workdir / "requests.json"
        target = self.workdir / "answers.json"
        source.write_text(json.dumps(requests), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        if sqlite_random_seed is not None:
            env["YF_ORACLE_SQLITE_RANDOM_SEED"] = str(sqlite_random_seed)
        done = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "ref_oracle_worker.py"),
                str(self.root),
                str(self.database),
                str(source),
                str(target),
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        if done.returncode != 0:
            raise RuntimeError("the reference worker failed:\n" + done.stderr[-3000:])
        return json.loads(target.read_text(encoding="utf-8"))


class YForumBackend:
    """The same data converted to the YForum schema, served by the recommendation service."""

    ROUTES = {
        "/read": "read",
        "/search": "search",
        "/read_mentions": "read_mentions",
        "/follow_suggestions": "follow_suggestions",
    }

    def __init__(self, dataset: Dataset, reference_db: Path, workdir: Path, seed: int = 0):
        self.workdir = Path(workdir)
        self.salt = f"{dataset.seed}:{dataset.n_users}"
        self.engine = create_database_engine(
            {"type": "sqlite", "sqlite": {"filename": "yforum.db"}}, self.workdir
        )
        self.report = convert(reference_db, self.engine, id_mapper=self.mapper)
        self.indexes = (
            indexes_enabled()
        )  # the Q-28 indexes: on by default, YF_DIFF_INDEXES=0 is the diagnostic run without
        self.services = build_services(
            self.engine, ServiceConfig(seed=seed, extra={"recsys_indexes": self.indexes})
        )
        self.to_int: Dict[str, int] = {}
        for table in ("user_mgmt", "post"):
            for row in dataset.rows(table):
                self.to_int[self.mapper(table, row["id"])] = row["id"]
        self.hashtag_int = {
            self.mapper("hashtags", row["id"]): row["id"] for row in dataset.rows("hashtags")
        }

    def search_hashtags(self, uid: int, window: int) -> List[int]:
        """The hashtags (reference ids) YForum's ``/search`` would draw from for this request."""
        repo = self.services.recsys_repo
        visibility = repo.current_round()["seq"] - window
        ids = repo.recent_hashtag_ids(self.mapper("user_mgmt", uid), visibility, SEARCH_LIMIT)
        return [self.hashtag_int[i] for i in ids]

    def mapper(self, table: str, old_id: int) -> str:
        return str(uuid.uuid5(NAMESPACE, f"{self.salt}:{table}:{old_id}"))

    def close(self) -> None:
        self.engine.dispose()

    def _to_yforum(self, payload: Any) -> Any:
        if not isinstance(payload, dict):
            return payload
        out = dict(payload)
        for name, table in ID_FIELDS.items():
            value = out.get(name)
            if isinstance(value, int) and not isinstance(value, bool):
                out[name] = self.mapper(table, value)
        return out

    def _to_reference(self, body: Any) -> Any:
        if isinstance(body, list):
            return [self.to_int.get(item, item) if isinstance(item, str) else item for item in body]
        if isinstance(body, dict):
            return {str(self.to_int.get(k, k)): self._to_reference(v) for k, v in body.items()}
        return body

    def request(self, path: str, payload: Any) -> Dict[str, Any]:
        method = getattr(self.services.recommendation_service, self.ROUTES[path])
        started = time.perf_counter()
        try:
            body = method(self._to_yforum(payload))
            status = 200
        except InvalidRequest as exc:
            body, status = None, exc.status
        except Exception:  # the reference answers 500 to anything it did not foresee
            body, status = None, 500
        elapsed = (time.perf_counter() - started) * 1000.0
        return {"status": status, "body": self._to_reference(body), "ms": elapsed}

    def run(self, requests: List[dict]) -> List[Dict[str, Any]]:
        return [self.request(item["path"], item.get("json")) for item in requests]


# ----------------------------------------------------------------------------------------------------------- requests

VARIANTS = (
    # name, parameters; visibility is filled in by ``read_requests`` (all rounds, or a short window)
    ("wide", {"limit": 10, "followers_ratio": 0.6}),
    ("short", {"limit": 7, "followers_ratio": 0.5, "window": 10}),
    (
        "hot-tuned",
        {
            "limit": 12,
            "followers_ratio": 1,
            "round_decay": 3.5,
            "hot_vote_thresh1": 1,
            "hot_vote_thresh2": 4,
            "hot_longtail_j1": 0.5,
            "hot_longtail_j2": 1.0,
        },
    ),
    ("articles", {"limit": 10, "followers_ratio": 0.5, "articles": True}),
)


def read_requests(
    dataset: Dataset,
    users: List[int],
    modes=READ_MODES,
    variants=VARIANTS,
) -> List[dict]:
    """``/read`` requests: every user, every mode, every variant. Each item carries ``tag`` for the report."""
    requests = []
    for uid in users:
        for mode in modes:
            for name, params in variants:
                body = {k: v for k, v in params.items() if k != "window"}
                window = params.get("window")
                body.update(
                    uid=uid,
                    mode=mode,
                    visibility_rounds=window if window else dataset.n_rounds + 5,
                )
                requests.append(
                    {
                        "path": "/read",
                        "json": body,
                        "tag": f"read:{mode}",
                        "variant": name,
                        "random": mode == "default",
                    }
                )
    return requests


def strip_tags(requests: List[dict]) -> List[dict]:
    return [{"method": "POST", "path": r["path"], "json": r["json"]} for r in requests]


# ----------------------------------------------------------------------------------------------------------- reports


@dataclass
class Report:
    """Counts of comparisons and differences by tag, and the first differences found."""

    comparisons: Counter = field(default_factory=Counter)
    differences: Counter = field(default_factory=Counter)
    samples: List[str] = field(default_factory=list)
    timings: Dict[str, Dict[str, List[float]]] = field(
        default_factory=lambda: defaultdict(lambda: {"reference": [], "yforum": []})
    )

    def add(self, tag: str, problem: Optional[str], detail: str = "") -> None:
        self.comparisons[tag] += 1
        if problem:
            self.differences[tag] += 1
            if len(self.samples) < 25:
                self.samples.append(f"{tag}: {problem} {detail}")

    def time(self, tag: str, reference_ms: float, yforum_ms: float) -> None:
        self.timings[tag]["reference"].append(reference_ms)
        self.timings[tag]["yforum"].append(yforum_ms)

    @property
    def total(self) -> int:
        return sum(self.comparisons.values())

    @property
    def different(self) -> int:
        return sum(self.differences.values())

    def table(self) -> str:
        lines = ["tag | comparisons | differences"]
        for tag in sorted(self.comparisons):
            lines.append(f"{tag} | {self.comparisons[tag]} | {self.differences[tag]}")
        return "\n".join(lines)

    def median_ms(self, tag: Optional[str] = None) -> Dict[str, float]:
        out = {}
        for side in ("reference", "yforum"):
            values = [
                v
                for name, sides in self.timings.items()
                if tag is None or name == tag
                for v in sides[side]
            ]
            out[side] = statistics.median(values) if values else float("nan")
        return out


# ------------------------------------------------------------------------------------------------------- comparators


def same_answer(ref: Dict[str, Any], got: Dict[str, Any]) -> Optional[str]:
    """Exact comparison of a status and a JSON body (5xx matches any 5xx: the reference sends an HTML page)."""
    if ref["status"] >= 500:
        return (
            None if got["status"] >= 500 else f"reference {ref['status']}, YForum {got['status']}"
        )
    if ref["status"] != got["status"]:
        return f"status {ref['status']} vs {got['status']}"
    if ref["body"] != got["body"]:
        return f"reference {ref['body']} YForum {got['body']}"
    return None


def same_numbers(ref: Any, got: Any, tolerance: float = 1e-9) -> Optional[str]:
    """Like ``same_answer`` for a dict of probabilities: same keys, values within ``tolerance``."""
    if not isinstance(ref, dict) or not isinstance(got, dict):
        return None if ref == got else f"reference {ref} YForum {got}"
    if set(ref) != set(got):
        return f"keys differ: only reference {sorted(set(ref) - set(got))} only YForum {sorted(set(got) - set(ref))}"
    for key in ref:
        if abs(float(ref[key]) - float(got[key])) > tolerance:
            return f"value of {key}: {ref[key]} vs {got[key]}"
    return None


def compare_requests(
    requests: List[dict], reference: List[dict], yforum: List[dict], report: Report
) -> None:
    """Compare every answer pair of a ``/read`` batch whose mode is not random."""
    for request, ref, got in zip(requests, reference, yforum):
        tag = f"{request['tag']}/{request['variant']}" if "variant" in request else request["tag"]
        report.time(request["tag"], ref["ms"], got["ms"])
        if request.get("random"):
            continue
        report.add(tag, same_answer(ref, got), json.dumps(request["json"]))


def compare_random_reads(
    requests: List[dict],
    reference: List[dict],
    yforum: List[dict],
    universe: Dict[int, List[int]],
    report: Report,
) -> None:
    """Random modes: same status, same length, every id in the candidate set (``universe`` by request index).

    ``universe[i]`` is the candidate set of request ``i`` (the reference answer to the same request with an unbounded
    limit); when the request asks for fewer than there are candidates both stacks return exactly ``limit`` ids.
    """
    for index, (request, ref, got) in enumerate(zip(requests, reference, yforum)):
        tag = f"{request['tag']}/{request['variant']}"
        report.time(request["tag"], ref["ms"], got["ms"])
        problem = None
        if ref["status"] != got["status"]:
            problem = f"status {ref['status']} vs {got['status']}"
        elif ref["status"] == 200:
            allowed = set(universe[index])
            limit = request["json"]["limit"]
            want = len(allowed) if limit < 0 else min(limit, len(allowed))
            if len(ref["body"]) != len(got["body"]) or len(got["body"]) != want:
                problem = f"lengths: reference {len(ref['body'])}, YForum {len(got['body'])}, expected {want}"
            elif not set(got["body"]) <= allowed:
                problem = f"ids outside the candidate set: {sorted(set(got['body']) - allowed)[:5]}"
            elif len(set(got["body"])) != len(got["body"]):
                problem = "repeated ids in a random sample"
        report.add(tag, problem, json.dumps(request["json"]))


def compare_unbounded(
    requests: List[dict], reference: List[dict], yforum: List[dict], report: Report
) -> None:
    """Candidate sets of the random modes: the unbounded answers must hold the same ids."""
    for request, ref, got in zip(requests, reference, yforum):
        problem = None
        if ref["status"] != got["status"]:
            problem = f"status {ref['status']} vs {got['status']}"
        elif ref["status"] == 200 and sorted(ref["body"]) != sorted(got["body"]):
            problem = f"candidate sets differ: {len(ref['body'])} vs {len(got['body'])}"
        report.add(request["tag"] + "/candidates", problem, json.dumps(request["json"]))


# ------------------------------------------------------------------------------------- /search and /read_mentions

SEARCH_VARIANTS = (("wide", None), ("short", 10))
SEARCH_LIMIT = 10


def search_requests(dataset: Dataset, users: List[int]) -> List[dict]:
    """``/search`` for every user over the whole history and a short window, plus requests the reference rejects."""
    requests = []
    for uid in users:
        for name, window in SEARCH_VARIANTS:
            body = {"uid": uid, "visibility_rounds": window or dataset.n_rounds + 5}
            requests.append({"path": "/search", "json": body, "tag": "search", "variant": name})
    ghost = 10**9
    for name, body in (
        ("unknown user", {"uid": ghost, "visibility_rounds": 5}),
        ("no uid", {"visibility_rounds": 5}),
        ("uid not a number", {"uid": "abc", "visibility_rounds": 5}),
        ("no visibility", {"uid": users[0]}),
        ("visibility not a number", {"uid": users[0], "visibility_rounds": "x"}),
    ):
        requests.append({"path": "/search", "json": body, "tag": "search", "variant": name})
    return requests


def _sql(database: Path, query: str, params=()) -> list:
    import sqlite3

    conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        return conn.execute(query, params).fetchall()
    finally:
        conn.close()


def _threshold(database: Path, window: int) -> int:
    return _sql(database, "SELECT max(id) FROM rounds")[0][0] - window


def reference_hashtags(database: Path, uid: int, window: int) -> List[int]:
    """The (at most 10) hashtags ``/search`` keeps, as the reference's ``LIMIT 10`` yields them: lowest ids first."""
    visibility = _threshold(database, window)
    return [
        h
        for (h,) in _sql(
            database,
            "SELECT DISTINCT hashtag_id FROM post_hashtags WHERE post_id IN "
            "(SELECT id FROM post WHERE user_id = ? AND round >= ?) ORDER BY hashtag_id LIMIT ?",
            (uid, visibility, SEARCH_LIMIT),
        )
    ]


def hashtag_rows(database: Path, hashtags: List[int], uid: int, window: int) -> List[int]:
    """The rows ``/search`` draws from for these hashtags (one post id per row), written by hand in SQL."""
    if not hashtags:
        return []
    marks = ",".join("?" * len(hashtags))
    return [
        p
        for (p,) in _sql(
            database,
            "SELECT ph.post_id FROM post_hashtags ph JOIN post p ON p.id = ph.post_id "
            f"WHERE ph.hashtag_id IN ({marks}) AND p.user_id != ? AND p.round >= ?",
            (*hashtags, uid, _threshold(database, window)),
        )
    ]


def first_use(database: Path, hashtags: List[int]) -> List[int]:
    """Sorted ids of the first post that used each hashtag (the order YForum rebuilds the creation order from, Q-25)."""
    if not hashtags:
        return []
    marks = ",".join("?" * len(hashtags))
    rows = _sql(
        database,
        f"SELECT min(post_id) FROM post_hashtags WHERE hashtag_id IN ({marks}) GROUP BY hashtag_id",
        tuple(hashtags),
    )
    return sorted(r[0] for r in rows)


def compare_search(
    requests, reference, yforum, database: Path, report: Report, backend=None
) -> None:
    """Same status; on 200 both answers are samples of ``min(10, rows)`` rows of the candidate set.

    The reference's candidate set comes from the 10 lowest hashtag ids. When ``backend`` is given, YForum's own hashtag
    choice is checked too: it must be the same ten, or (DV-4, Q-25) differ only by hashtags created by the very post at
    the cut, which have no recorded order; those requests are counted in the tag ``search/DV-4`` and checked against the
    rows of YForum's own hashtags.
    """
    for request, ref, got in zip(requests, reference, yforum):
        tag = f"search/{request['variant']}"
        body = request["json"]
        problem = None
        if ref["status"] != got["status"] and not (ref["status"] >= 500 and got["status"] >= 500):
            problem = f"status {ref['status']} vs {got['status']}"
        elif ref["status"] == 200:
            uid, window = body["uid"], int(body["visibility_rounds"])
            expected = reference_hashtags(database, uid, window)
            chosen = backend.search_hashtags(uid, window) if backend else expected
            allowed = {"reference": expected, "YForum": chosen}
            if sorted(chosen) != sorted(expected):
                if first_use(database, chosen) == first_use(database, expected):
                    tag = "search/DV-4"
                else:
                    problem = f"hashtags {sorted(chosen)} vs {sorted(expected)}"
            for side, answer in (("reference", ref["body"]), ("YForum", got["body"])):
                if problem:
                    break
                rows = Counter(hashtag_rows(database, allowed[side], uid, window))
                want = min(SEARCH_LIMIT, sum(rows.values()))
                if len(answer) != want:
                    problem = f"{side} answered {len(answer)} ids, expected {want}"
                elif Counter(answer) - rows:
                    problem = f"{side} answered rows outside the candidate set"
        report.add(tag, problem, json.dumps(body))


def open_mention_count(database: Path, uid: int, window: int) -> int:
    visibility = _threshold(database, window)
    return _sql(
        database,
        "SELECT count(*) FROM mentions WHERE user_id = ? AND round >= ? AND answered = 0",
        (uid, visibility),
    )[0][0]


def mention_phase(
    dataset: Dataset, users: List[int], database: Path, window: Optional[int], name: str
):
    """Requests that drain every user's mentions: one per open mention plus one that must answer 404."""
    requests = []
    for uid in users:
        rounds = window or dataset.n_rounds + 5
        count = open_mention_count(database, uid, rounds)
        body = {"uid": uid, "visibility_rounds": rounds}
        for _ in range(count + 1):
            requests.append(
                {"path": "/read_mentions", "json": body, "tag": "read_mentions", "variant": name}
            )
    return requests


def compare_mentions(requests, reference, yforum, report: Report) -> None:
    """Per user, the answers drained from both stacks: the same number of mentions, the same post ids (the order is random)."""
    by_user: Dict[int, Dict[str, list]] = defaultdict(lambda: {"reference": [], "yforum": []})
    variant = requests[0]["variant"] if requests else ""
    for request, ref, got in zip(requests, reference, yforum):
        uid = request["json"]["uid"]
        by_user[uid]["reference"].append(ref)
        by_user[uid]["yforum"].append(got)
    for uid, sides in by_user.items():
        problem = None
        shapes = {
            side: [
                (a["status"], sorted(a["body"]) if isinstance(a["body"], list) else a["body"])
                for a in answers
            ]
            for side, answers in sides.items()
        }
        ref_ok = sorted(
            x for a in sides["reference"] if isinstance(a["body"], list) for x in a["body"]
        )
        got_ok = sorted(
            x for a in sides["yforum"] if isinstance(a["body"], list) for x in a["body"]
        )
        if [s for s, _ in shapes["reference"]] != [s for s, _ in shapes["yforum"]]:
            problem = "the sequence of statuses differs"
        elif ref_ok != got_ok:
            problem = f"drained ids differ: {ref_ok} vs {got_ok}"
        elif shapes["reference"][-1][1] != shapes["yforum"][-1][1]:
            problem = f"last answer {shapes['reference'][-1]} vs {shapes['yforum'][-1]}"
        report.add(f"read_mentions/{variant}", problem, f"uid {uid}")


def mention_edge_requests(users: List[int]) -> List[dict]:
    out = []
    for name, body in (
        ("unknown user", {"uid": 10**9, "visibility_rounds": 5}),
        ("no uid", {"visibility_rounds": 5}),
        ("uid not a number", {"uid": "abc", "visibility_rounds": 5}),
        ("no visibility", {"uid": users[0]}),
    ):
        out.append(
            {"path": "/read_mentions", "json": body, "tag": "read_mentions", "variant": name}
        )
    return out


# ----------------------------------------------------------------------------------------------- /follow_suggestions

FOLLOW_VARIANTS = (
    ("n5-bias2", {"n_neighbors": 5, "leaning_biased": 2}),
    ("n10-bias1", {"n_neighbors": 10, "leaning_biased": 1}),
    ("n3-bias0", {"n_neighbors": 3, "leaning_biased": 0}),
    ("n40-bias3", {"n_neighbors": 40, "leaning_biased": 3}),
)


def follow_requests(users: List[int], modes=FOLLOW_MODES, variants=FOLLOW_VARIANTS) -> List[dict]:
    requests = []
    for uid in users:
        for mode in modes:
            for name, params in variants:
                body = dict(params, user_id=uid, mode=mode)
                requests.append(
                    {
                        "path": "/follow_suggestions",
                        "json": body,
                        "tag": f"follow:{mode}",
                        "variant": name,
                        "random": mode == "random" and params["n_neighbors"] >= 0,
                    }
                )
    return requests


def follow_edge_requests(users: List[int]) -> List[dict]:
    """Requests the reference answers in unusual ways: unreadable numbers, unknown users and modes, odd limits."""
    first = users[0]
    cases = [
        ("no mode is random", {"user_id": first, "n_neighbors": 4, "leaning_biased": 1}, True),
        (
            "unknown mode",
            {"user_id": first, "mode": "nope", "n_neighbors": 4, "leaning_biased": 1},
            False,
        ),
        (
            "mode null",
            {"user_id": first, "mode": None, "n_neighbors": 4, "leaning_biased": 1},
            False,
        ),
        (
            "unknown user random",
            {"user_id": 10**9, "mode": "random", "n_neighbors": 4, "leaning_biased": 1},
            False,
        ),
        (
            "unknown user jaccard",
            {"user_id": 10**9, "mode": "jaccard", "n_neighbors": 4, "leaning_biased": 1},
            False,
        ),
        ("no user_id", {"mode": "jaccard", "n_neighbors": 4, "leaning_biased": 1}, False),
        (
            "user_id not a number",
            {"user_id": "x", "mode": "jaccard", "n_neighbors": 4, "leaning_biased": 1},
            False,
        ),
        ("no n_neighbors", {"user_id": first, "mode": "jaccard", "leaning_biased": 1}, False),
        (
            "n_neighbors text",
            {"user_id": first, "mode": "jaccard", "n_neighbors": "x", "leaning_biased": 1},
            False,
        ),
        ("no leaning_biased", {"user_id": first, "mode": "jaccard", "n_neighbors": 4}, False),
        (
            "n_neighbors zero random",
            {"user_id": first, "mode": "random", "n_neighbors": 0, "leaning_biased": 1},
            False,
        ),
        (
            "n_neighbors zero preferential",
            {
                "user_id": first,
                "mode": "preferential_attachment",
                "n_neighbors": 0,
                "leaning_biased": 1,
            },
            False,
        ),
        (
            "n_neighbors negative random",
            {"user_id": first, "mode": "random", "n_neighbors": -1, "leaning_biased": 1},
            False,
        ),
        (
            "negative with negative bias random",
            {"user_id": first, "mode": "random", "n_neighbors": -1, "leaning_biased": -1},
            False,
        ),
        (
            "n_neighbors negative preferential",
            {
                "user_id": first,
                "mode": "preferential_attachment",
                "n_neighbors": -1,
                "leaning_biased": 2,
            },
            False,
        ),
        (
            "negative bias common_neighbors",
            {"user_id": first, "mode": "common_neighbors", "n_neighbors": 4, "leaning_biased": -2},
            False,
        ),
        (
            "numbers as text",
            {
                "user_id": first,
                "mode": "preferential_attachment",
                "n_neighbors": "6",
                "leaning_biased": "2",
            },
            False,
        ),
        (
            "numbers as floats",
            {
                "user_id": first,
                "mode": "preferential_attachment",
                "n_neighbors": 6.9,
                "leaning_biased": 2.5,
            },
            False,
        ),
        (
            "huge n_neighbors preferential",
            {
                "user_id": first,
                "mode": "preferential_attachment",
                "n_neighbors": 10**30,
                "leaning_biased": 1,
            },
            False,
        ),
        (
            "huge n_neighbors random",
            {"user_id": first, "mode": "random", "n_neighbors": 10**30, "leaning_biased": 1},
            False,
        ),
    ]
    out = []
    for name, body, random_mode in cases:
        out.append(
            {
                "path": "/follow_suggestions",
                "json": body,
                "tag": "follow:edge",
                "variant": name,
                "random": random_mode,
                # unbounded ``ORDER BY random()``: the same users in any order
                "unordered": body.get("mode") == "random" and body.get("n_neighbors") == -1,
            }
        )
    return out


def _same_probabilities(ref: Any, got: Any, tolerance: float = 1e-9) -> Optional[str]:
    """Like ``same_numbers`` and the keys must come in the same order (the client reads the dictionary in order)."""
    problem = same_numbers(ref, got, tolerance)
    if problem is None and isinstance(ref, dict) and list(ref) != list(got):
        return f"same keys, different order: {list(ref)[:6]} vs {list(got)[:6]}"
    return problem


def compare_follow(
    requests, reference, yforum, report: Report, leaning: Dict[int, str], universe: List[int]
) -> None:
    """Exact (values within 1e-9, same key order) except ``random``, which is checked by size, membership and weights."""
    for request, ref, got in zip(requests, reference, yforum):
        tag = f"{request['tag']}/{request['variant']}"
        report.time(request["tag"], ref["ms"], got["ms"])
        problem = None
        if ref["status"] != got["status"] and not (ref["status"] >= 500 and got["status"] >= 500):
            problem = f"status {ref['status']} vs {got['status']}"
        elif ref["status"] == 200 and request.get("random"):
            problem = _random_follow_problem(
                request["json"], ref["body"], got["body"], leaning, universe
            )
        elif ref["status"] == 200:
            same = same_numbers if request.get("unordered") else _same_probabilities
            problem = same(ref["body"], got["body"])
        report.add(tag, problem, json.dumps(request["json"]))


def _random_follow_problem(body, ref, got, leaning, universe) -> Optional[str]:
    """The ``random`` mode: ``n`` distinct users, each weighted ``leaning_biased`` if it shares the user's leaning, else 1."""
    n, bias = int(body["n_neighbors"]), int(body["leaning_biased"])
    source = leaning.get(body["user_id"])
    allowed = {str(u) for u in universe}  # JSON keys are strings
    for side, answer in (("reference", ref), ("YForum", got)):
        if not isinstance(answer, dict) or not set(answer) <= allowed:
            return f"{side}: not a dictionary of users"
        weights = {k: (bias if leaning[int(k)] == source else 1) for k in answer}
        total = sum(weights.values())
        if answer and abs(sum(answer.values()) - 1.0) > 1e-9:
            return f"{side}: probabilities do not add up to 1"
        for key, value in answer.items():
            if abs(value - weights[key] / total) > 1e-9:
                return f"{side}: weight of {key} is {value}, expected {weights[key] / total}"
        if bias >= 1 and len(answer) != min(n, len(universe)):
            return f"{side}: {len(answer)} users, expected {min(n, len(universe))}"
        if bias < 1 and len(answer) > n:
            return f"{side}: {len(answer)} users, at most {n} expected"
    return None


def indexes_enabled() -> bool:
    """YForum runs with the Q-28 indexes (the default configuration) unless ``YF_DIFF_INDEXES=0``."""
    return os.environ.get("YF_DIFF_INDEXES", "1").strip().lower() not in ("0", "false", "no", "off")


def record(report: Report, kind: str, dataset: Dataset) -> None:
    """Append one line of results to ``$YF_DIFF_REPORT`` (a JSON-lines file) when the variable is set: comparisons,
    differences and the median time of a request in the reference and in YForum, per ``kind`` and dataset size.
    """
    target = os.environ.get("YF_DIFF_REPORT")
    if not target:
        return
    line = {
        "kind": kind,
        "indexes": indexes_enabled(),
        "users": dataset.n_users,
        "comparisons": report.total,
        "differences": report.different,
        "by_tag": {
            t: [report.comparisons[t], report.differences[t]] for t in sorted(report.comparisons)
        },
        "median_ms": report.median_ms(),
        "requests_timed": sum(len(v["reference"]) for v in report.timings.values()),
    }
    with open(target, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")
