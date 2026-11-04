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
        self.services = build_services(self.engine, ServiceConfig(seed=seed))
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
