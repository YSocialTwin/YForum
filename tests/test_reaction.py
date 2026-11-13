"""ReactionService and ReactionProcessor (route /reaction; Q-5 fixed: no exponential growth of post_sentiment)."""

import logging

import pytest
from sqlalchemy import text

from tests.test_post_service import TID, post, user_payload
from YForum.legacy_ids import legacy_id
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YServer.action_processors.base_processor import ActionContext
from YForum.YServer.action_processors.reaction_processor import ReactionProcessor
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def env(sqlite_engine):
    stub = lambda t: {"pos": 0.6, "neg": 0.0, "neu": 0.4, "compound": 0.7}  # noqa: E731
    services = build_services(
        sqlite_engine,
        ServiceConfig(sentiment_annotation=True, sentiment_fn=stub),
        logging.getLogger("t"),
    )
    users = {n: services.user_service.register(user_payload(n))["id"] for n in ("u1", "u2")}
    return services, users


def react(services, users, name, pid, kind="like"):
    return services.reaction_service.add_reaction(
        {"user_id": users[name], "post_id": pid, "type": kind, "tid": TID}
    )


def test_reaction_is_stored_and_counted(env, sqlite_engine):
    services, users = env
    pid = post(services, users)
    answer = react(services, users, "u2", pid, "love")
    assert answer["status"] == 200 and answer["reaction_id"]
    react(services, users, "u1", pid)
    assert services.post_repo.get_post(pid)["reaction_count"] == 2
    with sqlite_engine.connect() as c:
        kinds = sorted(r[0] for r in c.execute(text("SELECT type FROM reactions")))
    assert kinds == ["like", "love"]


def test_reaction_to_a_missing_post_is_stored_and_answers_200(env):
    services, users = env
    assert react(services, users, "u1", legacy_id("post", 9999))["status"] == 200


@pytest.mark.parametrize(
    "data",
    [
        {"post_id": "{p}", "tid": TID, "type": "like", "user_id": legacy_id("user_mgmt", 999)},
        {"post_id": "{p}", "tid": TID, "user_id": "{u}"},
        {"post_id": "{p}", "tid": "x", "type": "like", "user_id": "{u}"},
        {"post_id": "abc", "tid": TID, "type": "like", "user_id": "{u}"},
    ],
)
def test_invalid_reactions_are_500_and_write_nothing(env, sqlite_engine, data):
    services, users = env
    pid = post(services, users)
    data = {k: (users["u1"] if v == "{u}" else pid if v == "{p}" else v) for k, v in data.items()}
    with pytest.raises(InvalidRequest) as info:
        services.reaction_service.add_reaction(data)
    assert info.value.status == 500
    with sqlite_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM reactions")).scalar() == 0


def test_sentiment_rows_grow_linearly_not_exponentially(env, sqlite_engine):
    """Q-5: 13 reactions on a post with two topic rows give 2 + 13 * 2 rows, not 2 * 2**13."""
    services, users = env
    pid = post(services, users, topics=[legacy_id("interests", 1), legacy_id("interests", 2)])
    for i in range(13):
        react(services, users, "u1" if i % 2 else "u2", pid, "like" if i % 3 else "dislike")
    with sqlite_engine.connect() as c:
        total = c.execute(text("SELECT count(*) FROM post_sentiment")).scalar()
        reactions = c.execute(
            text("SELECT count(*) FROM post_sentiment WHERE is_reaction=1")
        ).scalar()
    assert (total, reactions) == (2 + 26, 26)
    assert services.post_repo.get_post(pid)["reaction_count"] == 13


def test_processor_returns_the_id_created(env):
    services, users = env
    pid = post(services, users)
    processor = ReactionProcessor(services)
    context = ActionContext(current_round_id=TID, day=1, slot=1)
    ok = processor.process(ActionDTO(users["u2"], "LIKE", {"post_id": pid}), context)
    assert ok.success and len(ok.new_ids) == 1 and ok.metadata["reaction_id"] == ok.new_ids[0]
    bad = processor.process(
        ActionDTO(legacy_id("user_mgmt", 999), "LIKE", {"post_id": pid}), context
    )
    assert not bad.success and bad.error
    assert not processor.validate(ActionDTO(users["u2"], "LIKE", {}))
