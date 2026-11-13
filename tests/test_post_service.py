"""PostService and ThreadService (routes /post, /comment, /post_thread, /get_thread_tree, /get_thread_root, /get_post).

Expected answers are the ones recorded in the golden traces of s20_content (see tests/test_golden_replay.py for the
exact replay); here the services run over a temporary SQLite database with fresh UUIDs.
"""

import logging

import pytest

from YForum.legacy_ids import legacy_id
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit

TID = legacy_id("rounds", 3)


def user_payload(name):
    return {
        "name": name,
        "email": f"{name}@example.org",
        "password": "pw",
        "leaning": "left",
        "age": 30,
        "user_type": "llm_agent",
        "oe": "a",
        "co": "a",
        "ex": "a",
        "ag": "a",
        "ne": "a",
        "language": "en",
        "education_level": "master",
        "joined_on": legacy_id("rounds", 0),
        "round_actions": 3,
        "owner": "t",
        "gender": "male",
        "nationality": "it",
        "toxicity": "none",
    }


@pytest.fixture
def world(sqlite_engine):
    def make(config=None):
        services = build_services(sqlite_engine, config, logging.getLogger("t"))
        users = {
            n: services.user_service.register(user_payload(n))["id"] for n in ("u1", "u2", "u3")
        }
        return services, users

    return make


@pytest.fixture
def env(world):
    services, users = world()
    return services, users


def post(services, users, name="u1", text="A first post", **extra):
    data = {"user_id": users[name], "tweet": text, "tid": TID}
    data.update(extra)
    return services.post_service.create_post(data)["post_id"]


def comment(services, users, name, parent, text, **extra):
    data = {"user_id": users[name], "post_id": parent, "text": text, "tid": TID}
    data.update(extra)
    return services.post_service.create_comment(data)


def test_a_post_is_its_own_thread_root(env):
    services, users = env
    pid = post(services, users)
    row = services.post_repo.get_post(pid)
    assert row["thread_id"] == pid and row["comment_to"] == "-1" and row["shared_from"] == "-1"
    assert row["round"] == TID and row["reaction_count"] == 0


def test_post_input_rules(env):
    services, users = env
    with pytest.raises(InvalidRequest) as info:
        services.post_service.create_post({"user_id": users["u1"], "tweet": "---", "tid": TID})
    assert info.value.status == 422 and info.value.body["field"] == "tweet"
    for bad in (
        {"user_id": legacy_id("user_mgmt", 999), "tweet": "ghost", "tid": TID},
        {"user_id": users["u1"], "tweet": "no tid"},
        {"user_id": users["u1"], "tweet": "bad tid", "tid": "soon"},
    ):
        with pytest.raises(InvalidRequest) as info:
            services.post_service.create_post(bad)
        assert info.value.status == 500
    # a scaffold text is refused before the user is looked up, as in the reference
    with pytest.raises(InvalidRequest) as info:
        services.post_service.create_post(
            {"user_id": legacy_id("user_mgmt", 999), "tweet": "Write a new caption now", "tid": TID}
        )
    assert info.value.status == 422


def test_hashtags_topics_and_mentions(env, sqlite_engine):
    from sqlalchemy import text as sql

    services, users = env
    topic = legacy_id("interests", 1)
    pid = post(
        services,
        users,
        text="Note to @u3 myself @ghost",
        hashtags=["#a", "##", "#ok1", "#OK1"],
        topics=[topic],
        mentions=["@u3", "@ghost"],
    )
    assert services.post_repo.get_post_topic_ids(pid) == [topic]
    with sqlite_engine.connect() as c:
        tags = [r[0] for r in c.execute(sql("SELECT hashtag FROM hashtags"))]
        links = c.execute(sql("SELECT count(*) FROM post_hashtags")).scalar()
        mentions = c.execute(sql("SELECT user_id FROM mentions")).all()
    assert tags == ["ok1"] and links == 2  # short tags ignored, the first spelling is kept
    assert mentions == [(users["u3"],)]
    assert services.thread_service.get_post({"post_id": pid}) == "Note to @u3 myself"
    # a mention of oneself is stripped like an unknown user
    pid2 = post(services, users, text="hi @u1", mentions=["@u1"])
    assert services.thread_service.get_post({"post_id": pid2}) == "hi"


def test_comments_carry_the_root_of_the_thread_and_its_topics(env):
    services, users = env
    topic = legacy_id("interests", 2)
    root = post(services, users, topics=[topic])
    c1 = comment(services, users, "u2", root, "Agreed, but costs must be shared")["comment_id"]
    c2 = comment(services, users, "u3", c1, "Nested reply to the first comment")["comment_id"]
    for cid in (c1, c2):
        row = services.post_repo.get_post(cid)
        assert row["thread_id"] == root
        assert services.post_repo.get_post_topic_ids(cid) == [topic]
    assert services.post_repo.get_post(c2)["comment_to"] == c1
    assert services.thread_service.get_thread_root({"post_id": c2}) == root
    assert services.thread_service.get_post_community(c2)["topic_ids"] == [topic]


def test_comment_idempotency_and_dedupe(env):
    services, users = env
    root = post(services, users)
    first = comment(services, users, "u2", root, "Idempotency probe text", client_action_id="act-1")
    assert first["deduped"] is False
    same_token = comment(
        services, users, "u2", root, "Different text same token", client_action_id="act-1"
    )
    assert same_token == {"status": 200, "comment_id": first["comment_id"], "deduped": True}
    # the token is per author
    other = comment(services, users, "u3", root, "Different text", client_action_id="act-1")
    assert other["deduped"] is False
    # same author, parent, round and normalised text
    again = comment(services, users, "u2", root, "idempotency PROBE, text!")
    assert again["comment_id"] == first["comment_id"] and again["deduped"] is True
    # another round is a new comment
    later = services.post_service.create_comment(
        {
            "user_id": users["u2"],
            "post_id": root,
            "text": "Idempotency probe text",
            "tid": legacy_id("rounds", 4),
        }
    )
    assert later["deduped"] is False and later["comment_id"] != first["comment_id"]


def test_comment_errors(env):
    services, users = env
    root = post(services, users)
    for data, status in (
        (
            {
                "user_id": users["u2"],
                "post_id": legacy_id("post", 9999),
                "text": "Orphan",
                "tid": TID,
            },
            400,
        ),
        (
            {"user_id": legacy_id("user_mgmt", 999), "post_id": root, "text": "Ghost", "tid": TID},
            400,
        ),
        (
            {
                "user_id": users["u2"],
                "post_id": root,
                "text": "Memory context says hello",
                "tid": TID,
            },
            422,
        ),
        ({"user_id": users["u2"], "post_id": root, "text": "   ", "tid": TID}, 422),
        ({"user_id": users["u2"], "post_id": root, "text": "hi"}, 500),
    ):
        with pytest.raises(InvalidRequest) as info:
            services.post_service.create_comment(data)
        assert info.value.status == status
    assert info.value.status == 500


def test_a_comment_that_is_only_an_unknown_mention_is_deleted_but_its_id_is_returned(env):
    services, users = env
    root = post(services, users)
    result = comment(services, users, "u2", root, "@nobody", mentions=["@nobody"])
    assert result["deduped"] is False
    assert services.post_repo.get_post(result["comment_id"]) is None
    kept = comment(services, users, "u2", root, "hello @nobody there", mentions=["@nobody"])
    assert services.post_repo.get_post(kept["comment_id"])["tweet"] == "hello  there".strip()


def test_thread_views(env):
    services, users = env
    root = post(services, users, text="Should cities ban cars downtown?")
    c1 = comment(services, users, "u2", root, "Only with better transit first")["comment_id"]
    comment(services, users, "u3", c1, "Transit takes years")
    listing = services.thread_service.post_thread({"post_id": c1})
    assert listing == [
        "@u1 - Should cities ban cars downtown?\n",
        "@u2 - Only with better transit first\n",
        "@u3 - Transit takes years\n",
    ]
    assert services.thread_service.post_thread({"post_id": "abc"})["status"] == 400
    assert services.thread_service.post_thread({})["status"] == 400
    assert services.thread_service.post_thread(None)["status"] == 400
    assert (
        services.thread_service.post_thread({"post_id": legacy_id("post", 9999)})["status"] == 404
    )
    tree = services.thread_service.get_thread_tree({"post_id": c1, "limit": 2})
    assert tree["thread_root_id"] == root and [p["username"] for p in tree["posts"]] == ["u1", "u2"]
    assert tree["posts"][0]["comment_to"] is None and tree["posts"][1]["comment_to"] == root
    for limit in (0, -5, "x"):  # out-of-range limits fall back to the default of 200
        assert (
            len(services.thread_service.get_thread_tree({"post_id": root, "limit": limit})["posts"])
            == 3
        )
    for bad, status in (
        (None, 400),
        ({"post_id": None}, 400),
        ({"post_id": legacy_id("post", 5)}, 404),
    ):
        with pytest.raises(InvalidRequest) as info:
            services.thread_service.get_thread_tree(bad)
        assert info.value.status == status
    assert services.thread_service.get_thread_root({"post_id": legacy_id("post", 9999)}) == {
        "status": 404
    }
    with pytest.raises(InvalidRequest):
        services.thread_service.get_thread_root({})
    with pytest.raises(InvalidRequest):
        services.thread_service.get_post({"post_id": legacy_id("post", 9999)})


def test_annotations_follow_the_flags(world, sqlite_engine):
    from sqlalchemy import text as sql

    from YForum.YServer.classes.seed_data import seed_reference_data

    seed_reference_data(sqlite_engine)
    stub = lambda text: {"pos": 0.6, "neg": 0.0, "neu": 0.4, "compound": 0.7}  # noqa: E731
    services, users = world(
        ServiceConfig(sentiment_annotation=True, emotion_annotation=True, sentiment_fn=stub)
    )
    topic = legacy_id("interests", 1)
    root = post(services, users, topics=[topic], emotions=["joy", "nonsense"])
    child = comment(services, users, "u2", root, "A reply")["comment_id"]
    with sqlite_engine.connect() as c:
        sentiments = c.execute(
            sql("SELECT post_id, is_post, is_comment, sentiment_parent FROM post_sentiment")
        ).all()
        emotions = c.execute(sql("SELECT count(*) FROM post_emotions")).scalar()
    assert (root, 1, 0, "") in sentiments and (child, 0, 1, "pos") in sentiments
    assert emotions == 1  # the unknown emotion is ignored
    assert world()[0].config.sentiment_annotation is False
