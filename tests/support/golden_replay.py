"""Replay of the golden traces of the reference against YForum (layer 1 of the test strategy).

``tests/golden/<group>/requests.json`` holds the requests that were sent to YServerReddit and the answers it gave
(integer ids); ``db_snapshot.json`` the database after the run. ``replay_group`` sends every step of an F3 route through
``RouteClient`` and compares status and body; steps of other phases are skipped, except ``/reset`` and ``/shutdown``
which are mapped to the server. Every difference must be declared in ``tests/parity/deviations.md``.

Comparison rules (Q-4): status 5xx in the reference matches any 5xx (its body is an HTML page); 405 matches 405; any other
status and the JSON body must be equal once ids are mapped back to integers.
"""

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from tests.support.route_client import HANDLERS, SPECIAL, RouteClient

ROOT = Path(__file__).resolve().parents[2]
GROUPS = ("s10_time_users", "s20_content", "s30_misc", "s99_experiment")
DEVIATIONS = ROOT / "tests" / "parity" / "deviations.md"

# tables of F3 that a group can be compared on, with the columns that steps of other phases change and the reason
SNAPSHOT_TABLES = {
    "user_mgmt": {"left_on"},  # /churn (F8)
    "post": set(),
    "follow": set(),
    "reactions": set(),
    "reported": set(),
    "hashtags": set(),
    "post_hashtags": set(),
    "post_topics": set(),
    "mentions": set(),
    "recommendations": set(),
    "image_posts": set(),
    "images": {"article_id"},  # DV-16: no article behind the id the reference stores (F10)
}


# a post that has one of these set was created by a route of a later phase (images, shares, news)
LATER_PHASE_POST_COLUMNS = ("image_post_id", "image_id", "shared_from", "news_id")


SERVED_PHASES = ("F3", "F4", "F5", "F8", "F9", "F10")


def f3_paths() -> set:
    """Paths of the routes the replay serves (phases F3, F4, F5 and F8)."""
    with (ROOT / "tests" / "parity" / "routes.csv").open(newline="", encoding="utf-8") as handle:
        return {row["path"] for row in csv.DictReader(handle) if row["phase"] in SERVED_PHASES}


def load_steps(group: str) -> List[dict]:
    return json.loads(
        (ROOT / "tests" / "golden" / group / "requests.json").read_text(encoding="utf-8")
    )


def load_snapshot(group: str) -> Dict[str, list]:
    return json.loads(
        (ROOT / "tests" / "golden" / group / "db_snapshot.json").read_text(encoding="utf-8")
    )


def declared_deviations() -> Dict[Tuple[str, str], str]:
    """``(group, step name) -> deviation id`` for every step listed in ``tests/parity/deviations.md``."""
    found: Dict[Tuple[str, str], str] = {}
    if not DEVIATIONS.is_file():
        return found
    for line in DEVIATIONS.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 7 and re.fullmatch(r"DV-\d+", cells[0]):
            for ref in cells[2].split(";"):
                ref = ref.strip().strip("`")
                if ":" in ref:
                    group, name = ref.split(":", 1)
                    found[(group.strip(), name.strip())] = cells[0]
    return found


@dataclass
class StepOutcome:
    group: str
    name: str
    path: str
    kind: str
    outcome: str  # pass | fail | skipped
    expected: Any = None
    got: Any = None
    seed: bool = False
    detail: str = ""


def close_enough(expected: Any, got: Any, tolerance: float = 1e-9) -> bool:
    """Equality where floats may differ by ``tolerance`` (``/follow_suggestions``: see ``golden_replay.md``)."""
    if isinstance(expected, dict) and isinstance(got, dict):
        return set(expected) == set(got) and all(
            close_enough(expected[k], got[k]) for k in expected
        )
    if isinstance(expected, float) and isinstance(got, (int, float)):
        return abs(expected - got) <= tolerance
    return expected == got


# The traces were written with sorted keys, so the key order of a dict-form request is lost: the reference stored the
# features in the order of the original request (hobby, pet, n) and the replay can only send them sorted (hobby, n, pet).
# The order of those rows is compared against the live reference by tests/test_opinion_differential.py.
UNORDERED_STEPS = {"get_user_custom_features user 8"}


def matches(step: dict, status: int, body: Any) -> bool:
    expected = step["status"]
    if step["name"] in UNORDERED_STEPS and isinstance(body, list):
        key = lambda item: json.dumps(item, sort_keys=True)  # noqa: E731
        return status == expected and sorted(body, key=key) == sorted(step["response"], key=key)
    if expected >= 500:
        return status >= 500
    if expected == 405:
        return status == 405
    if step["path"] == "/follow_suggestions":
        return status == expected and close_enough(step["response"], body)
    return status == expected and body == step["response"]


def replay_group(group: str, client: RouteClient) -> List[StepOutcome]:
    served = f3_paths()
    outcomes: List[StepOutcome] = []
    for step in load_steps(group):
        path = step["path"]
        base = dict(
            group=group,
            name=step["name"],
            path=path,
            kind=step.get("kind", "normal"),
            seed=step["group"] == "s00_seed",
        )
        if path in RouteClient.SETUP and step["name"].startswith(
            "setup "
        ):  # only the steps that arrange data
            client.apply_setup(path, step.get("json"))
            outcomes.append(
                StepOutcome(outcome="skipped", detail="setup applied to the tables", **base)
            )
            continue
        if path not in served and path not in SPECIAL:
            outcomes.append(StepOutcome(outcome="skipped", detail="route of a later phase", **base))
            continue
        assert path in HANDLERS or path in SPECIAL, path
        status, body = client.request(
            step.get("method", "POST"), path, step.get("json"), step.get("query")
        )
        expected = (step["status"], step["response"] if step["status"] < 500 else "<html>")
        got = (status, body if status < 500 else "<html>")
        ok = matches(step, status, body)
        outcomes.append(
            StepOutcome(outcome="pass" if ok else "fail", expected=expected, got=got, **base)
        )
    return outcomes


def split_outcomes(group: str, outcomes: List[StepOutcome]):
    """``(unexpected, stale)``: failing steps that no deviation declares, declared steps that now match."""
    declared = {name for (g, name) in declared_deviations() if g == group}
    unexpected = [o for o in outcomes if o.outcome == "fail" and o.name not in declared]
    stale = [o for o in outcomes if o.outcome == "pass" and o.name in declared]
    return unexpected, stale


def snapshot_differences(group: str, client: RouteClient) -> List[str]:
    """Differences between the golden database snapshot and the database after the replay (F3 tables only).

    Limits: only the tables of SNAPSHOT_TABLES; columns that a later phase changes are left out; rows of posts that a
    later phase creates (image posts, shares: ``image_post_id``/``news_id``/``shared_from`` set) and the rows that link
    to them (and the hashtags only they use) are left out; reaction rows with a post id that is not a number are left out
    (DV-1).
    """
    golden = load_snapshot(group)
    problems: List[str] = []

    def kept_hashtags(links: list) -> set:
        return {link["hashtag_id"] for link in links if link["post_id"] not in skipped_posts}

    skipped_posts = {
        row["id"]
        for row in golden.get("post", [])
        if any(row.get(col) not in (None, -1) for col in LATER_PHASE_POST_COLUMNS)
    }
    for table, ignored in SNAPSHOT_TABLES.items():
        rows = golden.get(table)
        if rows is None:
            continue
        drop = set(ignored)

        def clean(row: dict, columns=None) -> dict:
            return {
                k: v for k, v in row.items() if k not in drop and (columns is None or k in columns)
            }

        if table == "reactions":
            # DV-1: the reference keeps a reaction row for a post id that is not a number before it answers 500
            rows = [r for r in rows if isinstance(r.get("post_id"), int)]
        if table == "recommendations":
            # DV-3: YForum writes no row for a user that does not exist
            known = {u["id"] for u in golden.get("user_mgmt", [])}
            rows = [r for r in rows if r["user_id"] in known]
            # the rows that were not written leave no gap in the ids of YForum: renumber the golden ones in order
            rows = [
                dict(r, id=n) for n, r in enumerate(sorted(rows, key=lambda r: r["id"]), start=1)
            ]
        if table == "post":
            rows = [r for r in rows if r["id"] not in skipped_posts]
        elif table in ("post_hashtags", "post_topics", "mentions", "reactions"):
            rows = [r for r in rows if r.get("post_id") not in skipped_posts]
        elif table == "hashtags":
            rows = [r for r in rows if r["id"] in kept_hashtags(golden.get("post_hashtags", []))]
        expected = sorted((clean(r) for r in rows), key=lambda r: r["id"])
        columns = set(rows[0]) if rows else None
        have = client.dump(table)
        if table == "post":
            have = [r for r in have if r["id"] not in skipped_posts]
        elif table in ("post_hashtags", "post_topics", "mentions", "reactions"):
            have = [r for r in have if r.get("post_id") not in skipped_posts]
        elif table == "hashtags":
            have = [r for r in have if r["id"] in kept_hashtags(client.dump("post_hashtags"))]
        got = sorted((clean(r, columns) for r in have), key=lambda r: r["id"])
        if expected != got:
            extra = [r["id"] for r in got if r not in expected]
            missing = [r["id"] for r in expected if r not in got]
            problems.append(
                f"{group}.{table}: ids only in YForum {extra}, only in the reference {missing}"
            )
    return problems
