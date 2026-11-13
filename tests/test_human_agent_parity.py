"""F11 validation: a person and an agent who do the same thing get the same effect on the database; offline applies the same rules.

The rows an action leaves are compared after the ids are replaced by what they stand for (the actor, the target, the round),
so the only difference allowed is who the actor is. The same actions through the offline gateway leave the same rows as
online, and the same invalid actions are refused with the same answers."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.support.federation_host import Forum
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YGateway import ForumHumanGateway, RateLimiter
from YForum.YGateway.offline import core_call, handle_offline
from YForum.YServer.classes.models import Base, User_mgmt

pytestmark = pytest.mark.unit

ACCOUNT = {"username": "ann", "email": "ann@x.org"}
WHO = {"username": "ann", "email": "ann@x.org"}
SKIP_COLUMNS = {"id", "seq", "iid", "fid", "rid"}


def snapshot(engine):
    out = {}
    with Session(engine) as s:
        for table in Base.metadata.sorted_tables:
            pk = [c.name for c in table.primary_key.columns]
            out[table.name] = {
                tuple(row._mapping[c] for c in pk): dict(row._mapping)
                for row in s.execute(select(table)).all()
            }
    return out


def new_rows(before, after, names):
    """The rows written since ``before`` with every id replaced by its meaning (``names``: id -> label).

    A row that was written is named after its table and its place in the order of writing (``post#0``), so that a row that
    points to another new row (a topic of a new post) compares by what it points to."""
    created = {}
    for table, found in after.items():
        fresh = [row for key, row in found.items() if key not in before.get(table, {})]
        fresh.sort(key=lambda row: row.get("seq") or 0)
        for i, row in enumerate(fresh):
            for column in ("id", "iid"):
                if isinstance(row.get(column), str):
                    created[row[column]] = f"{table}#{i}"
    rows = []
    for table, found in after.items():
        for key, row in found.items():
            if key in before.get(table, {}):
                continue
            clean = {}
            for column, value in row.items():
                if column in SKIP_COLUMNS or column.endswith("_seq"):
                    continue
                label = created.get(value) if isinstance(value, str) else None
                clean[column] = (
                    "SELF"
                    if label
                    and label.startswith(table + "#")
                    and value in (row.get("id"), row.get("iid"))
                    else (label or names.get(value, value))
                )
            rows.append((table, tuple(sorted((k, repr(v)) for k, v in clean.items()))))
    return sorted(rows)


class World:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.forum = Forum(folder, {"human": {"enabled": True}})
        self.server = self.forum.server
        self.gw = ForumHumanGateway(core_call(self.server), RateLimiter(10**6, 10**6))
        self.human = self.gw.register("5", ACCOUNT)[1]["account_id"]
        self.agent = self.forum.users[1]
        self.other = self.forum.users[2]
        self.post = self.forum.post(3, "the post everybody reacts to")
        self.names = {
            self.human: "ACTOR",
            self.agent: "ACTOR",
            self.other: "TARGET",
            self.post: "POST",
            self.server.current_round_id: "ROUND",
            self.forum.topics[1]: "TOPIC",
        }

    def as_human(self, action):
        before = snapshot(self.server.engine)
        status, out = self.gw.act(WHO, [action])
        assert status == 200 and out["ok"], out
        return new_rows(before, snapshot(self.server.engine), self.names)

    def as_agent(self, token, payload):
        before = snapshot(self.server.engine)
        [result] = self.server.apply_actions("c1", [ActionDTO(self.agent, token, payload)])
        assert result.success, result.error
        return new_rows(before, snapshot(self.server.engine), self.names)


@pytest.fixture()
def world(tmp_path):
    return World(tmp_path)


def test_a_person_and_an_agent_doing_the_same_thing_leave_the_same_rows(world):
    w = world
    pairs = [
        (
            {"action": "post", "text": "same thread", "community": "sport"},
            ("POST", {"content": "same thread", "topics": [w.forum.topics[1]]}),
        ),
        ({"action": "post", "text": "no community"}, ("POST", {"content": "no community"})),
        (
            {"action": "comment", "post_id": w.post, "text": "same comment"},
            ("COMMENT", {"post_id": w.post, "content": "same comment"}),
        ),
        ({"action": "react", "post_id": w.post, "type": "like"}, ("LIKE", {"post_id": w.post})),
        (
            {"action": "react", "post_id": w.post, "type": "dislike"},
            ("DISLIKE", {"post_id": w.post}),
        ),
        ({"action": "follow", "target": w.other}, ("FOLLOW", {"target": w.other})),
        ({"action": "unfollow", "target": w.other}, ("UNFOLLOW", {"target": w.other})),
        (
            {"action": "report", "post_id": w.post, "type": "toxic"},
            ("REPORT", {"post_id": w.post, "type": "toxic"}),
        ),
        (
            {"action": "report", "post_id": w.post, "type": "offensive"},
            ("REPORT", {"post_id": w.post, "type": "offensive"}),
        ),
    ]
    for human, (token, payload) in pairs:
        # each person does it first and the agent after: the rows of the second are compared with those of the first, so the
        # actions are chosen not to be deduplicated (different actor)
        theirs = w.as_human(human)
        ours = w.as_agent(token, payload)
        assert theirs == ours, (human, theirs, ours)
        assert theirs, human  # the action did write something


def test_the_same_invalid_requests_are_refused_the_same_way_by_a_person_and_an_agent(world):
    """An agent that sends a comment to a post that does not exist, or a report of an unknown type, fails as a person does."""
    w = world
    bad = [
        (
            {"action": "comment", "post_id": "missing", "text": "t"},
            ("COMMENT", {"post_id": "missing", "content": "t"}),
        ),
        (
            {"action": "react", "post_id": "missing", "type": "like"},
            ("LIKE", {"post_id": "missing"}),
        ),
        (
            {"action": "report", "post_id": "missing", "type": "toxic"},
            ("REPORT", {"post_id": "missing", "type": "toxic"}),
        ),
    ]
    for human, (token, payload) in bad:
        before = snapshot(w.server.engine)
        status, out = w.gw.act(WHO, [human])
        [agent] = w.server.apply_actions("c1", [ActionDTO(w.agent, token, payload)])
        assert out["ok"] is agent.success, (human, out, agent)
        assert new_rows(before, snapshot(w.server.engine), w.names) == []


def test_the_offline_gateway_leaves_the_same_rows_as_the_online_one(tmp_path):
    online, offline = World(tmp_path / "on"), World(tmp_path / "off")
    (tmp_path / "off_folder").mkdir()
    actions = lambda w: [  # noqa: E731
        {"action": "post", "text": "a thread", "community": "music"},
        {"action": "comment", "post_id": w.post, "text": "a comment"},
        {"action": "react", "post_id": w.post, "type": "like"},
        {"action": "follow", "target": w.other},
        {"action": "report", "post_id": w.post, "type": "toxic"},
        {"action": "post", "text": "x" * 4001},
        {"action": "share", "post_id": w.post},
        {"action": "react", "post_id": w.post, "type": "love"},
    ]
    for w in (online, offline):
        w.names[w.forum.topics[2]] = "TOPIC"
    before_on = snapshot(online.server.engine)
    status, answer_on = online.gw.act(WHO, actions(online))
    rows_on = new_rows(before_on, snapshot(online.server.engine), online.names)
    before_off = snapshot(offline.server.engine)
    status_off, answer_off = handle_offline(
        tmp_path / "off_folder",
        "act",
        dict(WHO, actions=actions(offline)),
        lambda folder: offline.server,
        running=lambda: False,
    )
    rows_off = new_rows(before_off, snapshot(offline.server.engine), offline.names)
    assert status == status_off == 200
    strip = lambda r: [
        {k: v for k, v in x.items() if k not in ("post_id", "comment_id")} for x in r["results"]
    ]  # noqa: E731
    assert strip(answer_on) == strip(answer_off)
    assert [r["ok"] for r in answer_on["results"]] == [
        True,
        True,
        True,
        True,
        True,
        False,
        False,
        False,
    ]
    assert rows_on == rows_off and rows_on


def test_offline_refuses_what_online_refuses_before_the_server_is_asked(tmp_path):
    w = World(tmp_path / "a")
    folder = tmp_path / "f"
    folder.mkdir()
    for body in (
        dict(WHO, actions=[]),
        dict(WHO, actions=[{"action": "post", "text": "t"}] * 21),
        {
            "username": "u1",
            "email": "u1@x.org",
            "actions": [{"action": "post", "text": "t"}],
        },  # an agent
        {"username": "nobody", "email": "n@x.org", "actions": [{"action": "post", "text": "t"}]},
        {"actions": [{"action": "post", "text": "t"}]},
    ):
        online = w.gw.act(body, body.get("actions"))
        offline = handle_offline(folder, "act", body, lambda f: w.server, running=lambda: False)
        assert online[0] == offline[0] and online[0] in (400, 403, 404), (body, online, offline)
