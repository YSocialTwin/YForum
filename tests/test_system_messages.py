"""SystemMessageService (route /get_active_system_messages).

Ported: YServerReddit tests/test_system_messages_route.py::test_get_active_system_messages_filters_user_and_round and
::test_get_active_system_messages_returns_empty_list_when_none_match. The other two tests of that file
(test_shadow_ban_filter_falls_back_when_table_missing, test_read_mentions_skips_shadow_banned_posts) exercise
/read_mentions and the shadow-ban filter of the recommender: they are ported with F4.
"""

import logging

import pytest
from sqlalchemy.orm import Session

from tests.test_post_service import user_payload
from YForum.ids import new_id
from YForum.legacy_ids import legacy_id
from YForum.YServer.classes.models import Round, SysMessage
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


@pytest.fixture
def env(sqlite_engine):
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    users = {n: services.user_service.register(user_payload(n))["id"] for n in ("u9", "u10")}
    rounds = {}
    with Session(sqlite_engine) as s:
        for n in range(1, 13):
            rounds[n] = new_id()
            s.add(Round(id=rounds[n], day=0, hour=n))
            s.flush()
        s.commit()
    return services, users, rounds


def add(engine, **kw):
    mid = new_id()
    with Session(engine) as s:
        s.add(SysMessage(id=mid, **kw))
        s.commit()
    return mid


def test_filters_user_and_round(env, sqlite_engine):
    """Port of test_get_active_system_messages_filters_user_and_round (rounds are numbered by seq)."""
    services, users, rounds = env
    active = add(
        sqlite_engine,
        type="moderation",
        to_uid=users["u9"],
        message="Prefix the reply with MOD NOTICE.",
        from_round=rounds[4],
        duration=4,
    )
    add(
        sqlite_engine,
        type="moderation",
        to_uid=users["u9"],
        message="Too early.",
        from_round=rounds[10],
        duration=2,
    )
    add(
        sqlite_engine,
        type="moderation",
        to_uid=users["u10"],
        message="Other user.",
        from_round=rounds[4],
        duration=4,
    )
    answer = services.system_message_service.get_active_system_messages(
        {"user_id": users["u9"], "tid": rounds[6]}
    )
    assert answer == [
        {
            "id": active,
            "type": "moderation",
            "message": "Prefix the reply with MOD NOTICE.",
            "to_uid": users["u9"],
            "from_round": rounds[4],
            "duration": 4,
        }
    ]


def test_duration_bounds_and_default_round(env, sqlite_engine):
    services, users, rounds = env
    add(sqlite_engine, type="m", to_uid=users["u9"], message="x", from_round=rounds[4], duration=4)
    ask = lambda tid: services.system_message_service.get_active_system_messages(  # noqa: E731
        {"user_id": users["u9"], "tid": tid}
    )
    assert [bool(ask(rounds[n])) for n in (3, 4, 8, 9)] == [False, True, True, False]
    # no tid: the latest round (12) is past the end of the message
    assert (
        services.system_message_service.get_active_system_messages({"user_id": users["u9"]}) == []
    )
    add(sqlite_engine, type="m", to_uid=users["u9"], message="open", from_round=None, duration=None)
    assert [m["message"] for m in ask(rounds[1])] == ["open"]


def test_returns_empty_list_when_none_match(env):
    """Port of test_get_active_system_messages_returns_empty_list_when_none_match + the golden edge cases."""
    services, users, rounds = env
    svc = services.system_message_service
    assert (
        svc.get_active_system_messages(
            {"user_id": legacy_id("user_mgmt", 987654), "tid": rounds[6]}
        )
        == []
    )
    assert svc.get_active_system_messages({"user_id": None}) == []
    assert svc.get_active_system_messages({"user_id": users["u9"], "tid": "x"}) == []
    for bad in (None, [], {"user_id": "abc"}):
        with pytest.raises(InvalidRequest) as info:
            svc.get_active_system_messages(bad)
        assert info.value.status == 500


def test_unplaced_round_makes_every_message_inactive_but_legacy_round_ids_work(env, sqlite_engine):
    services, users, rounds = env
    add(
        sqlite_engine,
        type="m",
        to_uid=users["u9"],
        message="x",
        from_round=legacy_id("rounds", 2),
        duration=None,
    )
    svc = services.system_message_service
    # rounds of the golden replay have no row: the number they were built from is used
    assert svc.get_active_system_messages({"user_id": users["u9"], "tid": legacy_id("rounds", 5)})
    assert not svc.get_active_system_messages(
        {"user_id": users["u9"], "tid": legacy_id("rounds", 1)}
    )
