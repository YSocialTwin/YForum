"""ReportService, ReportProcessor and the moderation schema.

Ported: YServerReddit tests/test_report_route.py::test_report_route_persists_report (the reference test patches the
session; here the report is read back from the database) and tests/test_moderation_schema.py (the tables and columns
that ``ensure_moderation_schema`` adds exist in a database created by ``apply_migrations``; the old ``to_round``
column is converted by ``legacy_convert``, tested in tests/test_legacy_convert.py).
"""

import logging

import pytest
from sqlalchemy import create_engine, inspect, text

from tests.test_post_service import TID, post, user_payload
from YForum.legacy_ids import legacy_id
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YServer.action_processors.base_processor import ActionContext
from YForum.YServer.action_processors.report_processor import ReportProcessor
from YForum.YServer.classes.schema_migrations import apply_migrations
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def env(sqlite_engine):
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    users = {n: services.user_service.register(user_payload(n))["id"] for n in ("u1", "u2")}
    return services, users


def rows(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT type, to_uid, to_post, from_uid, tid FROM reported")).all()


def test_report_route_persists_report(env, sqlite_engine):
    """Port of test_report_route_persists_report."""
    services, users = env
    pid = post(services, users, "u1")
    answer = services.report_service.report_post(
        {"user_id": users["u2"], "post_id": pid, "type": "offensive", "tid": TID}
    )
    assert answer["status"] == 200 and answer["report_id"]
    assert rows(sqlite_engine) == [("offensive", users["u1"], pid, users["u2"], TID)]


def test_type_is_trimmed_and_lowered_and_checked(env, sqlite_engine):
    services, users = env
    pid = post(services, users, "u1")
    base = {"user_id": users["u2"], "post_id": pid, "tid": TID}
    assert services.report_service.report_post({**base, "type": " Toxic "})["status"] == 200
    assert services.report_service.report_post({**base, "type": "spam"}) == {
        "status": 400,
        "error": "invalid report type",
    }
    assert [r[0] for r in rows(sqlite_engine)] == ["toxic"]


def test_unknown_user_or_post_is_404_in_the_body(env):
    services, users = env
    pid = post(services, users, "u1")
    ghost_post = {
        "user_id": users["u2"],
        "post_id": legacy_id("post", 9999),
        "type": "toxic",
        "tid": TID,
    }
    ghost_user = {
        "user_id": legacy_id("user_mgmt", 999),
        "post_id": pid,
        "type": "toxic",
        "tid": TID,
    }
    assert services.report_service.report_post(ghost_post) == {"status": 404}
    assert services.report_service.report_post(ghost_user) == {"status": 404}


def test_missing_fields_are_500(env):
    services, users = env
    pid = post(services, users, "u1")
    with pytest.raises(InvalidRequest) as info:
        services.report_service.report_post({"user_id": users["u2"], "post_id": pid, "tid": TID})
    assert info.value.status == 500
    with pytest.raises(InvalidRequest):
        services.report_service.report_post(
            {"user_id": users["u2"], "post_id": pid, "type": "toxic", "tid": "x"}
        )


def test_processor(env, sqlite_engine):
    services, users = env
    pid = post(services, users, "u1")
    context = ActionContext(current_round_id=TID, day=1, slot=1)
    processor = ReportProcessor(services)
    ok = processor.process(ActionDTO(users["u2"], "REPORT_TOXIC", {"post_id": pid}), context)
    assert ok.success and ok.metadata["report_id"] == ok.new_ids[0]
    ok = processor.process(
        ActionDTO(users["u2"], "REPORT", {"post_id": pid, "type": "offensive"}), context
    )
    assert ok.success
    bad = processor.process(
        ActionDTO(users["u2"], "REPORT", {"post_id": pid, "type": "spam"}), context
    )
    assert not bad.success and "invalid report type" in bad.error
    assert [r[0] for r in rows(sqlite_engine)] == ["toxic", "offensive"]


def test_moderation_schema_exists_in_a_new_database(tmp_path):
    """Port of test_ensure_moderation_schema_adds_tables_and_post_column."""
    engine = create_engine(f"sqlite:///{tmp_path / 'moderation.db'}")
    apply_migrations(engine)
    inspector = inspect(engine)
    names = set(inspector.get_table_names())
    assert {"sys_messages", "reported", "stress_reward", "agent_custom_features"} <= names
    columns = lambda table: {c["name"] for c in inspector.get_columns(table)}  # noqa: E731
    assert {"moderated", "is_moderation_comment"} <= columns("post")
    assert "cover_image" in columns("user_mgmt")
    assert "duration" in columns("sys_messages") and "to_round" not in columns("sys_messages")
    assert "stubborn" in columns("agent_opinion")
    assert {"id", "uid", "variable", "value", "type", "action", "tid"} <= columns("stress_reward")
    engine.dispose()
