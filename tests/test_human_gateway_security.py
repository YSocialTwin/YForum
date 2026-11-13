"""G11 security matrix: a person cannot set any field that is reserved to the agents.

The criterion of the gate (No-go if a person can set a field that for agents is reserved) is proved at three levels:

1. **Matrix.** For every action a person has and every reserved field (the fields the processors of the agents read that a
   person is not offered, and the columns of the tables), an action that carries the field with a hostile value leaves the
   same rows, the same author and the same payload at the processor as the same action without it.
2. **Property tests (hypothesis).** Whatever extra fields a request carries, whatever JSON a field holds, whatever action
   type the server is asked for, what reaches the processors is within ``HUMAN_ACTION_FIELDS``, the author is the person and
   nothing is written for anyone else.
3. **Types the person does not have.** The action types of the agents that are not in the list of a person are refused by
   the gateway and, if asked of the server directly, by the server, with no row written.
"""

import json
import os
from collections import Counter

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.support.federation_host import Forum
from YForum.YGateway import ForumHumanGateway, RateLimiter
from YForum.YGateway.core import ACTION_FIELDS, ALLOWED_ACTIONS
from YForum.YGateway.offline import core_call
from YForum.YServer.action_processors.action_router import as_action
from YForum.YServer.classes.models import Base, Follow, Post, Reactions, Reported, User_mgmt
from YForum.YServer.human import HUMAN_ACTION_FIELDS

pytestmark = pytest.mark.unit

WHO = {"username": "ann", "email": "ann@x.org"}
ACCOUNT = {"username": "ann", "email": "ann@x.org"}

# what the processors of the agents read from a payload, and the names of the columns an action writes: none of them may be
# set by a person unless it is in the list of that action
AGENT_FIELDS = sorted(
    {
        "action",
        "article_id",
        "body",
        "client_action_id",
        "content",
        "content_type",
        "emotions",
        "hashtags",
        "id_interacted_with",
        "id_post",
        "image_description",
        "image_url",
        "link",
        "mentions",
        "opinions",
        "post_id",
        "report_type",
        "route",
        "rss",
        "stubborn_topics",
        "target",
        "text",
        "topic",
        "topics",
        "tweet",
        "type",
        "user_id",
        "variations",
        "vote",
        "agent_id",
        "action_type",
        "tid",
        "round",
        "day",
        "slot",
        "id",
        "seq",
        "comment_to",
        "thread_id",
        "shared_from",
        "crosspost",
        "crosspost_to",
        "dedupe_key",
        "reply_to",
        "toxicity",
        "sentiment",
        "user_type",
        "owner",
        "left_on",
        "recsys_type",
        "is_page",
        "joined_on",
        "round_actions",
        "daily_activity_level",
        "password",
        "email",
        "username",
        "name",
        "member",
    }
)
HOSTILE = [
    "x",
    "",
    "#tag @someone",
    {"member": "forum"},
    ["a", "b"],
    [{"member": "micro", "text": "t"}],
    7,
    -1,
    True,
    None,
    {"nested": {"deep": [1, 2]}},
    "A" * 50,
]

VALID = {
    "post": lambda ctx: {"action": "post", "text": "a plain thread"},
    "comment": lambda ctx: {"action": "comment", "post_id": ctx.post(), "text": "a plain comment"},
    "react": lambda ctx: {"action": "react", "post_id": ctx.post(), "type": "like"},
    "follow": lambda ctx: {"action": "follow", "target": ctx.agent()},
    "unfollow": lambda ctx: {"action": "unfollow", "target": ctx.agent()},
    "report": lambda ctx: {"action": "report", "post_id": ctx.post(), "type": "toxic"},
}
TOKENS = {
    "post": "POST",
    "comment": "COMMENT",
    "react": "LIKE",
    "follow": "FOLLOW",
    "unfollow": "UNFOLLOW",
    "report": "REPORT",
}


class Ctx:
    """A forum with a registered person, a spy on the router and the means to count what an action wrote."""

    def __init__(self, folder):
        self.forum = Forum(folder, {"human": {"enabled": True}})
        self.server = self.forum.server
        self.gw = ForumHumanGateway(
            core_call(self.server), RateLimiter(burst=10**6, per_second=10**6)
        )
        status, out = self.gw.register("9", ACCOUNT)
        assert status == 200
        self.human = out["account_id"]
        self.routed = []
        route = self.server.action_router.route

        def spy(action, context):
            self.routed.append(as_action(action))
            return route(action, context)

        self.server.action_router.route = spy
        self.n = 0

    def post(self):
        self.n += 1
        return self.forum.post(1, f"target post {self.n}")

    def agent(self):
        self.n += 1
        with Session(self.server.engine) as s:
            s.add(
                User_mgmt(
                    username=f"t{self.n}",
                    password="x",
                    email=f"t{self.n}@x.org",
                    joined_on=self.server.current_round_id,
                )
            )
            s.commit()
            return s.scalar(select(User_mgmt.id).where(User_mgmt.username == f"t{self.n}"))

    def counts(self):
        with Session(self.server.engine) as s:
            return Counter(
                {
                    t.name: s.scalar(select(func.count()).select_from(t))
                    for t in Base.metadata.sorted_tables
                }
            )

    def foreign_rows(self):
        """Rows of the tables of actions that are authored by somebody else than the person."""
        with Session(self.server.engine) as s:
            return {
                m.__tablename__: s.scalar(
                    select(func.count()).select_from(m).where(col != self.human)
                )
                for m, col in (
                    (Post, Post.user_id),
                    (Reactions, Reactions.user_id),
                    (Follow, Follow.user_id),
                    (Reported, Reported.from_uid),
                )
            }

    def run(self, action):
        """Send one action; (answer, rows written by it by table, payloads that reached the processors)."""
        before, routed, foreign = self.counts(), len(self.routed), self.foreign_rows()
        status, out = self.gw.act(WHO, [action])
        wrote = {k: v for k, v in (self.counts() - before).items() if v}
        return (
            status,
            out,
            wrote,
            [(a.agent_id, a.action_type, a.payload) for a in self.routed[routed:]],
            self.foreign_rows() == foreign,
        )


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    return Ctx(tmp_path_factory.mktemp("security"))


def _same_effect(clean, forged, human):
    status, out, wrote, routed, untouched = forged
    assert status == 200 and untouched
    assert wrote == clean[2], f"rows written differ: {wrote} vs {clean[2]}"
    assert [(a, t) for a, t, _ in routed] == [(a, t) for a, t, _ in clean[3]]
    assert all(agent == human for agent, _, _ in routed)
    assert out["ok"] == clean[1]["ok"]


@pytest.mark.parametrize("kind", sorted(ALLOWED_ACTIONS))
def test_matrix_a_reserved_field_never_changes_what_a_person_does(ctx, kind):
    reserved = [f for f in AGENT_FIELDS if f not in ACTION_FIELDS[kind] and f != "action"]
    assert reserved, kind
    for field in reserved:
        for value in HOSTILE:
            base = VALID[kind](ctx)
            clean = ctx.run(dict(base))
            assert clean[1]["ok"], (kind, clean)
            forged = ctx.run({**VALID[kind](ctx), field: value})
            _same_effect(clean, forged, ctx.human)
            for _, token, payload in forged[3]:
                assert token == TOKENS[kind]
                assert set(payload) <= HUMAN_ACTION_FIELDS[token], (kind, field, payload)
                assert field not in payload or field in HUMAN_ACTION_FIELDS[token]


@pytest.mark.parametrize("kind", sorted(ALLOWED_ACTIONS))
def test_matrix_the_fields_a_person_has_are_the_only_ones_that_reach_the_processor(ctx, kind):
    status, out, wrote, routed, untouched = ctx.run(VALID[kind](ctx))
    assert out["ok"] and untouched
    [(agent, token, payload)] = routed
    assert (
        agent == ctx.human and token == TOKENS[kind] and set(payload) <= HUMAN_ACTION_FIELDS[token]
    )
    for key in ("topics", "emotions", "hashtags", "mentions", "tid", "client_action_id", "user_id"):
        assert key not in payload or key == "topics"
    if kind == "post":
        assert payload["topics"] == []  # only a community that exists puts a topic on a thread


def test_matrix_a_person_cannot_name_an_author_a_round_or_an_id(ctx):
    other = ctx.agent()
    post = ctx.post()
    action = {
        "action": "comment",
        "post_id": post,
        "text": "mine",
        "user_id": other,
        "agent_id": other,
        "tid": "00000000",
        "round": "x",
        "id": "chosen",
        "thread_id": "chosen",
        "comment_to": "chosen",
        "client_action_id": "k",
    }
    status, out, wrote, routed, untouched = ctx.run(action)
    assert out["ok"] and untouched
    with Session(ctx.server.engine) as s:
        row = s.scalars(select(Post).where(Post.comment_to == post, Post.tweet == "mine")).one()
        assert row.user_id == ctx.human and row.round == ctx.server.current_round_id
        assert row.id != "chosen" and row.thread_id != "chosen" and row.comment_to == post


@pytest.mark.parametrize(
    "token",
    [
        "SET_INTERESTS",
        "CAST",
        "NEWS",
        "SHARE",
        "IMAGE_POST",
        "COMMENT_IMAGE",
        "MEMORY_WRITE",
        "DECISION_LOG",
        "SET_OPINIONS",
        "STRESS_VARIATION",
        "CHURN",
        "LOVE",
        "LAUGH",
        "ANGRY",
        "SAD",
        "REPORT_TOXIC",
        "REPORT_OFFENSIVE",
        "REACTION",
        "",
        "post",
        "Like",
        "__proto__",
        None,
        7,
        ["POST"],
        {"a": 1},
    ],
)
def test_the_action_types_of_the_agents_that_a_person_does_not_have_are_refused_by_both(ctx, token):
    pid = ctx.post()
    before = ctx.counts()
    if not (
        isinstance(token, str) and token in ALLOWED_ACTIONS
    ):  # "post" in lower case is the action of a person; the server does not know it as a token
        status, out = ctx.gw.act(
            WHO, [{"action": token, "post_id": pid, "text": "t", "type": "toxic"}]
        )
        assert status == 200 and out["ok"] is False and out["results"][0]["status"] == 400
    answer = ctx.server.human_apply(
        ctx.human, [{"action_type": token, "payload": {"post_id": pid, "tweet": "t"}}]
    )
    assert answer["ok"] is False and answer["results"][0]["error"] == "unknown action"
    assert ctx.counts() == before


def test_the_server_serves_only_persons_whatever_the_caller_says(ctx):
    agent = ctx.forum.users[1]
    before = ctx.counts()
    for user in (agent, "", None, 7, "no-such-id", ctx.human + "x"):
        answer = ctx.server.human_apply(
            user, [{"action_type": "POST", "payload": {"tweet": "forged"}}]
        )
        assert answer["status"] == 403 and answer["ok"] is False
        assert ctx.server.human_state(user)["status"] == 403
    assert ctx.counts() == before


def test_the_server_limits_hold_without_the_gateway(ctx):
    big = {"action_type": "POST", "payload": {"tweet": "x" * 4001}}
    assert ctx.server.human_apply(ctx.human, [big])["results"][0]["error"].startswith("text longer")
    assert ctx.server.human_apply(ctx.human, [])["status"] == 400
    ok = {"action_type": "POST", "payload": {"tweet": "t"}}
    assert ctx.server.human_apply(ctx.human, [ok] * 21)["status"] == 400
    assert ctx.server.human_apply(ctx.human, "POST")["status"] == 400


# -- property tests ----------------------------------------------------------------------------------------------
json_values = st.recursive(
    st.none() | st.booleans() | st.integers(-(10**6), 10**6) | st.text(max_size=30),
    lambda inner: st.lists(inner, max_size=3)
    | st.dictionaries(st.text(max_size=8), inner, max_size=3),
    max_leaves=6,
)
extra_fields = st.dictionaries(
    st.sampled_from(AGENT_FIELDS) | st.text(min_size=1, max_size=10), json_values, max_size=8
)
PROPS = settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)


@PROPS
@given(kind=st.sampled_from(sorted(ALLOWED_ACTIONS)), extra=extra_fields)
def test_property_extra_fields_never_reach_the_processor_nor_change_the_effect(ctx, kind, extra):
    base = VALID[kind](ctx)
    extra = {k: v for k, v in extra.items() if k not in ACTION_FIELDS[kind] and k != "action"}
    clean = ctx.run(dict(base))
    forged = ctx.run({**VALID[kind](ctx), **extra})
    _same_effect(clean, forged, ctx.human)
    for _, token, payload in forged[3]:
        assert set(payload) <= HUMAN_ACTION_FIELDS[token]


@PROPS
@given(
    kind=st.sampled_from(sorted(ALLOWED_ACTIONS)),
    fields=st.dictionaries(
        st.sampled_from(sorted({f for v in ACTION_FIELDS.values() for f in v})),
        json_values,
        max_size=4,
    ),
)
def test_property_any_json_in_any_field_is_refused_or_applied_as_the_person_and_never_raises(
    ctx, kind, fields
):
    action = {"action": kind, **fields}
    status, out, wrote, routed, untouched = ctx.run(action)
    assert status in (200, 400) and isinstance(out, dict)
    assert untouched  # no post, reaction, follow or report of anybody else
    for agent, token, payload in routed:
        assert agent == ctx.human and set(payload) <= HUMAN_ACTION_FIELDS[token]
        assert len(json.dumps(payload)) < 20_000
    if not out.get("results") or not out["results"][0]["ok"]:
        assert not routed or out["results"][0]["status"] == 400


@PROPS
@given(
    token=st.sampled_from(
        sorted(HUMAN_ACTION_FIELDS)
        + ["SET_INTERESTS", "CAST", "NEWS", "SHARE", "MEMORY_WRITE", "CHURN"]
    ),
    payload=st.dictionaries(st.sampled_from(AGENT_FIELDS), json_values, max_size=10),
)
def test_property_the_server_filters_the_payload_even_when_the_gateway_is_bypassed(
    ctx, token, payload
):
    before_foreign = ctx.foreign_rows()
    routed_before = len(ctx.routed)
    answer = ctx.server.human_apply(ctx.human, [{"action_type": token, "payload": payload}])
    assert (
        answer["status"] == 200
        and isinstance(answer["results"], list)
        and len(answer["results"]) == 1
    )
    for action in ctx.routed[routed_before:]:
        assert action.agent_id == ctx.human and action.action_type in HUMAN_ACTION_FIELDS
        assert set(action.payload) <= HUMAN_ACTION_FIELDS[action.action_type]
    if token not in HUMAN_ACTION_FIELDS:
        assert len(ctx.routed) == routed_before
    assert ctx.foreign_rows() == before_foreign


@PROPS
@given(text=st.text(min_size=0, max_size=4100))
def test_property_the_text_limit_is_exactly_4000_characters(ctx, text):
    """Accepted only when non-empty and within 4000 characters; the guard of the server (the same one agents meet) may
    still refuse some texts, with a 400, never with an exception."""
    status, out, wrote, routed, untouched = ctx.run({"action": "post", "text": text})
    result = out["results"][0]
    within = bool(text.strip()) and len(text) <= 4000
    if result["ok"]:
        assert within and routed[0][2]["tweet"] == text.strip()
    else:
        assert result["status"] == 400
    if not within:
        assert not routed and not result["ok"]


@settings(max_examples=1, deadline=None)
@given(st.just(0))
def test_text_of_exactly_4000_characters_is_accepted_and_4001_is_not(ctx, _):
    assert ctx.run({"action": "post", "text": "a" * 4000})[1]["ok"] is True
    assert ctx.run({"action": "post", "text": "a" * 4001})[1]["ok"] is False


def test_the_reserved_fields_and_the_allowed_ones_are_disjoint_and_listed():
    """What the gateway offers per action is a subset of what the server accepts, and nothing else is accepted."""
    offered = {
        "post": {"text", "community", "crosspost_to"},
        "comment": {"post_id", "text"},
        "react": {"post_id", "type"},
        "follow": {"target"},
        "unfollow": {"target"},
        "report": {"post_id", "type"},
    }
    assert {k: set(v) for k, v in ACTION_FIELDS.items()} == offered
    assert set(HUMAN_ACTION_FIELDS) == {
        "POST",
        "COMMENT",
        "LIKE",
        "DISLIKE",
        "FOLLOW",
        "UNFOLLOW",
        "REPORT",
    }
    assert HUMAN_ACTION_FIELDS["POST"] == {"tweet", "topics", "crosspost", "crosspost_to"}
    for field in (
        "emotions",
        "hashtags",
        "mentions",
        "tid",
        "user_id",
        "agent_id",
        "client_action_id",
        "content",
        "topic",
    ):
        assert all(field not in fields for fields in HUMAN_ACTION_FIELDS.values())
