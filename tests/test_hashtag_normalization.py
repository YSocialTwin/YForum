"""Canonical form of hashtags and their extraction from a text (the file is the copy of the reference module)."""

import logging

import pytest

from tests.test_post_service import TID, user_payload
from YForum.hashtag_text import extract_hashtags, hashtag_key, normalize_hashtag
from YForum.YClient.llm_agent.reference_methods import Agent
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("#Climate", "Climate"),
        ("climate", "climate"),
        ("  #climate  ", "climate"),
        ("#c'è", "c'è"),
        ("#c’èdavvero", "c’èdavvero"),
        ("#'quoted'", "quoted"),
        ("a-b", "a"),
        ("a b", "a"),
        ("", ""),
        (None, ""),
        ("#", ""),
        ("étude", "étude"),  # NFC
    ],
)
def test_normalize_hashtag(raw, expected):
    assert normalize_hashtag(raw) == expected


def test_tags_that_differ_in_case_or_hash_are_the_same_key():
    assert hashtag_key("#Climate") == hashtag_key("climate") == hashtag_key("CLIMATE")


def test_extraction_keeps_order_and_drops_duplicates_by_key():
    text = "Great #Climate news, more #climate and #Energy_2 today, also #c'è and #c’è."
    assert extract_hashtags(text) == ["Climate", "Energy_2", "c'è", "c’è"]


def test_the_client_extraction_is_the_one_of_the_reference_method():
    agent = Agent.__new__(Agent)
    text = "ciao @mario guarda #Roma e #roma, #c'è @luisa"
    assert agent._Agent__extract_components(text, c_type="hashtags") == ["#Roma", "#roma", "#c'è"]
    assert agent._Agent__extract_components(text, c_type="mentions") == ["@mario", "@luisa"]
    assert agent._Agent__extract_components(text, c_type="other") == []


def test_the_server_stores_one_hashtag_per_spelling_and_links_each_post(sqlite_engine):
    from sqlalchemy import text as sql

    services = build_services(sqlite_engine, ServiceConfig(), logging.getLogger("t"))
    author = services.user_service.register(user_payload("u1"))["id"]
    first = services.post_service.create_post(
        {"user_id": author, "tweet": "one", "tid": TID, "hashtags": ["#Climate", "#ab"]}
    )["post_id"]
    services.post_service.create_post(
        {"user_id": author, "tweet": "two", "tid": TID, "hashtags": ["#climate"]}
    )
    services.post_service.create_comment(
        {
            "user_id": author,
            "post_id": first,
            "text": "short tag ok",
            "tid": TID,
            "hashtags": ["#ab"],
        }
    )
    with sqlite_engine.connect() as con:
        tags = con.execute(sql("select hashtag from hashtags order by rowid")).all()
        links = con.execute(sql("select count(*) from post_hashtags")).scalar()
    # "#ab" is shorter than 3 characters: ignored on a post, kept on a comment (reference behavior)
    assert [t[0] for t in tags] == ["Climate", "ab"]
    assert links == 3
