"""F3 foundations: text guards, identifier hook, service factory, id helpers.

The text-guard cases are the ones the golden traces of ``/post`` and ``/comment`` exercise (s20_content).
"""

import logging

import pytest

from YForum import ids
from YForum.hashtag_text import normalize_hashtag
from YForum.legacy_ids import legacy_id
from YForum.YServer import service_factory
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.text_guard import (
    comment_dedupe_key,
    prompt_scaffold_body,
    sanitize_generated_text,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text",
    [
        "Memory context says hello",
        "Write a new caption now",
        "   ",
        "",
        "joy, anger",
        "no emotions were found",
    ],
)
def test_scaffold_and_emotion_payloads_become_empty(text):
    assert sanitize_generated_text(text, max_len=4000) == ""


def test_normal_text_is_kept_and_truncated():
    assert sanitize_generated_text("Only with better transit first", max_len=4000) == (
        "Only with better transit first"
    )
    assert len(sanitize_generated_text("x" * 5000, max_len=4000)) == 4000


def test_dedupe_key_ignores_case_punctuation_and_spaces():
    assert comment_dedupe_key("Hello,  World!") == comment_dedupe_key("hello world")
    assert comment_dedupe_key("...") is None
    assert prompt_scaffold_body("tweet") == {
        "status": 422,
        "error": "prompt_scaffold_detected",
        "field": "tweet",
    }


def test_hashtag_normalisation_is_the_reference_one():
    assert normalize_hashtag("##") == ""
    assert normalize_hashtag("#Ok1") == "Ok1"


def test_table_factory_replaces_new_id_and_can_be_removed():
    ids.set_table_factory(lambda table: legacy_id(table, 7))
    try:
        assert ids.new_id_for("post") == legacy_id("post", 7)
    finally:
        ids.set_table_factory(None)
    assert ids.new_id_for("post") != legacy_id("post", 7)


def test_id_helpers():
    good = legacy_id("post", 3)
    assert is_id(good) and not is_id(3) and not is_id("abc") and not is_id(None)
    assert require_id(good, "post_id") == good
    with pytest.raises(InvalidRequest) as info:
        require_id("abc", "post_id")
    assert info.value.status == 500
    with pytest.raises(InvalidRequest):
        require_key({}, "user_id")
    with pytest.raises(InvalidRequest):
        require_key(None, "user_id")


def test_factory_builds_an_empty_container(sqlite_engine):
    services = service_factory.build_services(sqlite_engine, logger=logging.getLogger("t"))
    assert services.config.sentiment_annotation is False
    cfg = service_factory.ServiceConfig.from_simulation(
        {"simulation": {"emotion_annotation": True}}
    )
    assert cfg.emotion_annotation and not cfg.toxicity_annotation
