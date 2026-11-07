"""The five ``/federation/*`` routes against the reference server: the same scenario, the same answers (F11).

The golden traces cannot hold these routes (``tests/parity/golden-exclusions.md``: the reference registers them only after
``init_federation``, which needs a coordinator), so they are covered here. The reference (YServerReddit, through
``tools/ref_federation_worker.py``: the application of its own federation tests, a clean database with users 1..3 and the
adapter with accounts g1..g3, no gate) and YForum (the methods ``federation_*`` of a ``ForumServerCore`` with the adapter of
YForum) receive the same steps: membership changes (g1 active, g2 dormant, g3 left, then g2 back), the inactive users, the
destinations of each user, the provisioned accounts with and without ``all``, the adoption of two accounts, the attention
multipliers. User ids are numbers in the reference and UUIDs in YForum: both are compared as ``u<n>``.

Declared differences (DV-19): a missing ``user_id`` answers 422 on both sides (the text of the error is not compared); the
reference refuses a ``user_id`` that is not an integer, YForum has no integers (D-1), so that case is not sent.
Skipped when the SDK, the reference checkout or the reference dependencies are not there.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support import federation_sdk

federation_sdk.require()

from ysocial_federation.schemas import MembershipChange  # noqa: E402

from tests.support.differential import reference_root  # noqa: E402
from tests.support.federation_host import Forum  # noqa: E402
from YForum.YServer.federation import visibility  # noqa: E402
from YForum.YServer.federation.adapter import YForumAdapter  # noqa: E402
from YForum.YServer.services.errors import InvalidRequest  # noqa: E402

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = [
    {"method": "GET", "path": "/federation/inactive_users"},
    {
        "membership": [
            ["g1", "active", 0, "initial"],
            ["g2", "dormant", 0, "initial"],
            ["g3", "left", 0, "initial"],
        ]
    },
    {"method": "GET", "path": "/federation/inactive_users"},
    {"method": "GET", "path": "/federation/destinations", "args": {"user_id": 1}},
    {"method": "GET", "path": "/federation/destinations", "args": {"user_id": 2}},
    {"method": "GET", "path": "/federation/destinations"},
    {"method": "GET", "path": "/federation/provisioned"},
    {"method": "GET", "path": "/federation/provisioned", "args": {"all": "1"}},
    {"method": "POST", "path": "/federation/provisioned/adopted", "json": {"user_ids": [1, 2]}},
    {"method": "GET", "path": "/federation/provisioned"},
    {"method": "GET", "path": "/federation/attention"},
    {"membership": [["g2", "active", 24, "join"]]},
    {"method": "GET", "path": "/federation/inactive_users"},
    {"method": "GET", "path": "/federation/attention"},
]
METHODS = {
    "/federation/inactive_users": "federation_inactive_users",
    "/federation/destinations": "federation_destinations",
    "/federation/provisioned": "federation_provisioned",
    "/federation/provisioned/adopted": "federation_provisioned_adopted",
    "/federation/attention": "federation_attention",
}


def reference_answers(tmp_path):
    root = reference_root()
    if not (root / "y_server").is_dir():
        pytest.skip("the reference checkout is not available (set YFORUM_REF_ROOT)")
    scenario, out = tmp_path / "scenario.json", tmp_path / "out.json"
    steps = [
        {k: v for k, v in step.items() if k != "args"}
        | (
            {"path": step["path"] + "?" + "&".join(f"{a}={b}" for a, b in step["args"].items())}
            if "args" in step
            else {}
        )
        for step in SCENARIO
    ]
    scenario.write_text(json.dumps(steps))
    folder = federation_sdk.sdk_folder()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(folder) if folder else "", env.get("PYTHONPATH", "")])
    )
    done = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "ref_federation_worker.py"),
            str(root),
            str(scenario),
            str(out),
        ],
        capture_output=True,
        text=True,
        env=env,
    )
    if done.returncode == 3:
        pytest.skip("the reference cannot import the federation SDK")
    if done.returncode != 0:
        pytest.skip("the reference server cannot run here:\n" + done.stderr[-1500:])
    return json.loads(out.read_text())


def yforum_answers(tmp_path):
    (tmp_path / "yforum").mkdir()
    forum = Forum(tmp_path / "yforum")
    adapter = YForumAdapter("forum", 1, host=forum.server, accounts=forum.accounts)
    forum.server.services.config.extra["federation_adapter"] = adapter
    forum.server._federation_adapter = adapter
    forum.server.federation_service = visibility.FederationService(adapter)
    visibility.install()
    names = {uid: f"u{n}" for n, uid in forum.users.items()}
    out = []
    try:
        for step in SCENARIO:
            if "membership" in step:
                adapter.apply_membership([MembershipChange(*row) for row in step["membership"]])
                continue
            data = dict(step.get("args") or step.get("json") or {})
            if "user_id" in data:
                data["user_id"] = forum.users[data["user_id"]]
            if "user_ids" in data:
                data["user_ids"] = [forum.users[i] for i in data["user_ids"]]
            try:
                body, status = getattr(forum.server, METHODS[step["path"]])(data), 200
            except InvalidRequest as exc:
                body, status = exc.body, exc.status
            body = json.loads(json.dumps(body, default=str))
            out.append({"status": status, "body": _named(body, names)})
        return out
    finally:
        visibility.uninstall()


def _named(value, names):
    """Ids as ``u<n>`` in lists, dict keys and values."""
    if isinstance(value, dict):
        return {names.get(k, k): _named(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_named(v, names) for v in value]
    return names.get(value, value)


def _reference_named(value):
    if isinstance(value, dict):
        return {
            (f"u{k}" if str(k).isdigit() else k): (
                [f"u{v}" for v in value[k]] if k == "inactive" else _reference_named(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_reference_named(v) for v in value]
    return value


def _normal(answer, path):
    body = answer["body"]
    if answer["status"] == 422:
        return {"status": 422}
    if path == "/federation/inactive_users":
        body = {"inactive": sorted(body["inactive"])}
    return {"status": answer["status"], "body": body}


def test_federation_routes_answer_as_the_reference(tmp_path):
    reference = reference_answers(tmp_path)
    mine = yforum_answers(tmp_path)
    steps = [s for s in SCENARIO if "membership" not in s]
    assert len(reference) == len(mine) == len(steps)
    problems = []
    for step, ref, got in zip(steps, reference, mine):
        ref = {"status": ref["status"], "body": _reference_named(ref["body"])}
        a, b = _normal(ref, step["path"]), _normal(got, step["path"])
        if a != b:
            problems.append(
                f"{step['path']} {step.get('args') or step.get('json') or ''}: reference {a} / YForum {b}"
            )
    assert problems == []
    # the scenario really exercised the routes: someone was inactive, then the answer changed when g2 came back
    inactive = [
        _normal({"status": r["status"], "body": _reference_named(r["body"])}, step["path"])
        for step, r in zip(steps, reference)
        if step["path"] == "/federation/inactive_users"
    ]
    assert {"status": 200, "body": {"inactive": ["u2", "u3"]}} in inactive
    assert {"status": 200, "body": {"inactive": ["u3"]}} in inactive
