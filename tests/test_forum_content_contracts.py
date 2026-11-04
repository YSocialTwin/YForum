"""Contracts of the forum content routes, as behavior.

The reference tests (YServerReddit tests/test_forum_content_contracts.py) read the source of the routes and look for
strings; here each contract is checked on what the services do:

* ``test_forum_comments_copy_thread_topics``  -> test_comments_copy_the_topics_of_the_thread
* ``test_forum_comment_route_resolves_thread_root_before_persisting`` -> test_comment_row_is_written_with_its_thread_root
* ``test_forum_thread_lookup_routes_use_resolved_thread_root`` -> test_thread_lookups_use_the_resolved_root
* ``test_image_posts_fallback_to_image_subreddit_topic`` -> not an F3 route (``/image_post``, F10)
"""

import logging

import pytest
from sqlalchemy import text

from YForum.legacy_ids import legacy_id
from YForum.YServer.service_factory import build_services
from tests.test_post_service import TID, comment, post, user_payload

pytestmark = pytest.mark.unit


@pytest.fixture
def env(sqlite_engine):
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    users = {n: services.user_service.register(user_payload(n))["id"] for n in ("u1", "u2", "u3")}
    return services, users


def test_comments_copy_the_topics_of_the_thread(env, sqlite_engine):
    services, users = env
    topics = [legacy_id("interests", 1), legacy_id("interests", 2)]
    root = post(services, users, topics=topics)
    first = comment(services, users, "u2", root, "A reply on the thread")["comment_id"]
    second = comment(services, users, "u3", first, "A reply on the reply")["comment_id"]
    with sqlite_engine.connect() as conn:
        rows = conn.execute(text("SELECT post_id, topic_id FROM post_topics")).all()
    for comment_id in (first, second):
        assert sorted(t for p, t in rows if p == comment_id) == sorted(topics)


def test_comment_row_is_written_with_its_thread_root(env, sqlite_engine):
    """The root is resolved before the insert: no moment where the comment exists without ``thread_id``."""
    services, users = env
    root = post(services, users)
    child = comment(services, users, "u2", root, "Child comment")["comment_id"]
    grandchild = comment(services, users, "u3", child, "Grandchild comment")["comment_id"]
    with sqlite_engine.connect() as conn:
        threads = dict(conn.execute(text("SELECT id, thread_id FROM post")).all())
    assert threads[child] == root and threads[grandchild] == root and threads[root] == root
    # a parent whose own thread_id is missing (an older database) is resolved through comment_to
    with sqlite_engine.begin() as conn:
        conn.execute(text("UPDATE post SET thread_id = NULL WHERE id = :i"), {"i": child})
    late = comment(services, users, "u1", child, "Reply to a row without thread id")["comment_id"]
    assert services.post_repo.get_post(late)["thread_id"] == root


def test_thread_lookups_use_the_resolved_root(env, sqlite_engine):
    services, users = env
    root = post(services, users, text="Root text")
    child = comment(services, users, "u2", root, "Child text")["comment_id"]
    with sqlite_engine.begin() as conn:  # the row the client asks about has no thread_id of its own
        conn.execute(text("UPDATE post SET thread_id = NULL WHERE id = :i"), {"i": child})
    assert services.thread_service.get_thread_root({"post_id": child}) == root
    listing = services.thread_service.post_thread({"post_id": child})
    assert listing == ["@u1 - Root text\n"]  # only rows whose thread_id is the root are listed
    assert services.thread_service.get_thread_tree({"post_id": child})["thread_root_id"] == root
