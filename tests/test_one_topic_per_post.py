"""A post has one topic (drawn by the client); a comment copies the topics of its thread root."""

import logging
import random

import pytest

from tests.test_post_service import TID, user_payload
from YForum.YClient.topic_sampling import pick_topic_index
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


def test_the_client_picks_exactly_one_index_or_none():
    data = [{"count": 3}, {"count": 1}, {"count": 2}]
    assert isinstance(pick_topic_index(data), int) and 0 <= pick_topic_index(data) < 3
    assert pick_topic_index([]) is None
    assert pick_topic_index(None) is None
    assert pick_topic_index([{"count": 0}, {"count": 0}]) is None


def test_the_post_topic_rows_follow_the_topics_sent(sqlite_engine):
    from sqlalchemy import text as sql

    services = build_services(
        sqlite_engine,
        ServiceConfig(
            sentiment_annotation=True,
            sentiment_fn=lambda t: {"pos": 0.1, "neg": 0.2, "neu": 0.7, "compound": -0.1},
        ),
        logging.getLogger("t"),
    )
    interests = services.interest_service
    interests.set_interests(["music", "sport"])
    topic = interests.repo.find_interest_id("music")
    author = services.user_service.register(user_payload("u1"))["id"]
    pid = services.post_service.create_post(
        {"user_id": author, "tweet": "a post", "tid": TID, "topics": [topic]}
    )["post_id"]
    cid = services.post_service.create_comment(
        {"user_id": author, "post_id": pid, "text": "a comment", "tid": TID}
    )["comment_id"]
    other = services.post_service.create_comment(
        {"user_id": author, "post_id": cid, "text": "a reply", "tid": TID}
    )["comment_id"]
    with sqlite_engine.connect() as con:
        rows = con.execute(sql("select post_id, topic_id from post_topics")).all()
        sentiment = con.execute(sql("select post_id, topic_id from post_sentiment")).all()
    assert sorted(r[0] for r in rows) == sorted([pid, cid, other])
    assert {r[1] for r in rows} == {topic}
    assert len(sentiment) == 3  # one sentiment row per topic of each text


def test_the_draw_is_one_topic_per_call_with_the_numpy_generator():
    import numpy as np

    data = [{"count": 1}, {"count": 1}]
    rng = np.random.RandomState(0)
    draws = [pick_topic_index(data, rng) for _ in range(20)]
    assert set(draws) <= {0, 1} and len(draws) == 20
    assert random.Random(0)  # the rule-based variant is tested in test_weighted_topic_selection
