"""UserService against a temporary SQLite database (routes /register, /get_user, /get_user_id, /user_exists,
/update_user, /get_user_from_post, /get_username_from_post, /timeline of the reference).

The expected answers are the ones recorded in the golden traces of s10_time_users.
"""

import logging

import pytest

from YForum.legacy_ids import legacy_id
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit

ROUND0 = legacy_id("rounds", 0)


def payload(name="g10a", email=None, **extra):
    data = {
        "name": name,
        "email": email or f"{name}@example.org",
        "password": "pw",
        "leaning": "left",
        "age": 99,
        "user_type": "llm_agent",
        "oe": "high",
        "co": "medium",
        "ex": "low",
        "ag": "medium",
        "ne": "low",
        "language": "en",
        "education_level": "master",
        "joined_on": ROUND0,
        "round_actions": 3,
        "owner": "golden",
        "gender": "male",
        "nationality": "Italian",
        "toxicity": "none",
    }
    data.update(extra)
    return data


@pytest.fixture
def svc(sqlite_engine):
    return build_services(sqlite_engine, logger=logging.getLogger("t")).user_service


def test_register_creates_once_and_returns_the_id(svc):
    first = svc.register(payload())
    again = svc.register(payload())
    assert first["status"] == 200 and again == {"status": 200, "id": first["id"]}
    assert svc.user_exists({"name": "g10a", "email": "g10a@example.org"}) == {
        "status": 200,
        "id": first["id"],
    }


def test_register_name_or_email_clash_answers_404_in_the_body(svc):
    svc.register(payload())
    assert svc.register(payload(email="other@example.org")) == {"status": 404}
    assert svc.register(payload(name="other", email="g10a@example.org")) == {"status": 404}


def test_register_defaults_and_profession_quirk(svc):
    svc.register(payload())
    user = svc.get_user({"username": "g10a", "email": "g10a@example.org"})
    assert user["daily_activity_level"] == 1 and user["profession"] == "unknown"
    svc.register(payload("g10e", daily_activity_level=0, profession="nurse", age=0))
    user = svc.get_user({"username": "g10e", "email": "g10e@example.org"})
    assert user["daily_activity_level"] == 0 and user["profession"] == "nurse"
    # the profession is mandatory only when daily_activity_level is present
    broken = payload("g10f", daily_activity_level=1)
    with pytest.raises(InvalidRequest) as info:
        svc.register(broken)
    assert info.value.status == 500


@pytest.mark.parametrize("change", [{"age": "abc"}, {"joined_on": 0}, {"joined_on": "x"}])
def test_register_invalid_values_are_500(svc, change):
    with pytest.raises(InvalidRequest) as info:
        svc.register(payload("bad", **change))
    assert info.value.status == 500


def test_register_missing_key_is_500(svc):
    data = payload("bad")
    del data["age"]
    with pytest.raises(InvalidRequest) as info:
        svc.register(data)
    assert info.value.status == 500


def test_get_user_shape_and_not_found(svc):
    uid = svc.register(payload())["id"]
    user = svc.get_user({"username": "g10a", "email": "g10a@example.org"})
    assert user["id"] == uid and user["rec_sys"] == "default" and user["frec_sys"] == "default"
    assert user["age"] == 99 and user["password"] == "pw" and user["joined_on"] == ROUND0
    with pytest.raises(InvalidRequest) as info:
        svc.get_user({"username": "g10a", "email": "wrong@example.org"})
    assert info.value.status == 404
    with pytest.raises(InvalidRequest) as info:
        svc.get_user({"username": "g10a"})
    assert info.value.status == 500


def test_get_user_id(svc):
    uid = svc.register(payload())["id"]
    assert svc.get_user_id({"username": "g10a"}) == {"id": uid}
    assert svc.get_user_id({"username": "ghost"}) == {"id": None}
    assert svc.get_user_id({"username": ""}) == {"id": None}
    with pytest.raises(InvalidRequest):
        svc.get_user_id({})


def test_update_user_sets_recommenders_and_ignores_unknown(svc):
    svc.register(payload())
    assert svc.update_user(
        {"username": "g10a", "email": "g10a@example.org", "recsys_type": "x"}
    ) == {"status": 200}
    assert svc.update_user(
        {"username": "g10a", "email": "g10a@example.org", "frecsys_type": "y"}
    ) == {"status": 200}
    user = svc.get_user({"username": "g10a", "email": "g10a@example.org"})
    assert (user["rec_sys"], user["frec_sys"]) == ("x", "y")
    assert svc.update_user({"username": "ghost", "email": "g@x", "recsys_type": "x"}) == {
        "status": 200
    }
    with pytest.raises(InvalidRequest):
        svc.update_user({"email": "g10a@example.org"})


def test_author_of_a_post_and_timeline(sqlite_engine, svc):
    from sqlalchemy.orm import Session

    from YForum.ids import new_id
    from YForum.YServer.classes.models import Post, Reactions

    uid = svc.register(payload())["id"]
    other = svc.register(payload("g10b"))["id"]
    p1, p2, c1 = new_id(), new_id(), new_id()
    with Session(sqlite_engine) as s:
        s.add(Post(id=p1, tweet="first", round=ROUND0, user_id=uid, thread_id=p1))
        s.add(Post(id=p2, tweet="second", round=ROUND0, user_id=uid, thread_id=p2))
        s.add(Post(id=c1, tweet="reply", round=ROUND0, user_id=other, comment_to=p1, thread_id=p1))
        s.add(Reactions(round=ROUND0, user_id=other, post_id=p1, type="like"))
        s.add(Reactions(round=ROUND0, user_id=other, post_id=p1, type="dislike"))
        s.commit()
    assert svc.get_user_from_post({"post_id": p1}) == "g10a"
    assert svc.get_user_from_post({"post_id": legacy_id("post", 9999)}) == {
        "error": "Post not found",
        "status": 404,
    }
    assert svc.get_username_from_post({"post_id": c1}) == {
        "status": 200,
        "user_id": other,
        "username": "g10b",
    }
    for bad in (None, "abc", 5):
        assert svc.get_username_from_post({"post_id": bad}) == {
            "error": "Invalid post_id",
            "status": 400,
        }
    assert svc.get_username_from_post({}) == {"error": "Invalid post_id", "status": 400}
    timeline = svc.timeline({"user_id": uid})
    assert [t["post"] for t in timeline] == ["second", "first"]  # newest first
    first = timeline[1]
    assert (first["likes"], first["dislikes"], first["comments"], first["reposts"]) == (1, 1, 1, 0)
    assert svc.timeline({"user_id": other})[0]["post"] == "reply"
    with pytest.raises(InvalidRequest):
        svc.timeline({"user_id": legacy_id("user_mgmt", 99999)})
    with pytest.raises(InvalidRequest):
        svc.timeline({})
