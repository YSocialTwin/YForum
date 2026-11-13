"""Ported from YSocial y_web/tests/test_forum_opinion_topic_fallback.py.

The first test of the original reads the source of the reference route; it is kept as a check of the reference
checkout (skipped when it is absent), with the literals of the pinned commit (the walk to the root is now
``_resolve_thread_root_id``, same behavior). The second needs a local experiment database that is not part of the
repository; its scenario (comments that have the topics of their thread root and none of their own) is built
here and run against the YForum services.
"""

import logging
from pathlib import Path

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.service_factory import build_services

pytestmark = pytest.mark.unit

_REFERENCE = (
    Path(__file__).resolve().parents[2] / "YServerReddit/y_server/routes/content_management.py"
)


@pytest.mark.skipif(not _REFERENCE.exists(), reason="the reference checkout is not present")
def test_forum_server_topic_routes_fall_back_to_thread_root():
    source = _REFERENCE.read_text()
    # the pinned reference (efc237a) moved the walk to ``_resolve_thread_root_id``; the behavior is the original one
    assert "post = db.session.scalars(select(Post).filter_by(id=post_id)).first()" in source
    assert "if not direct_topics:" in source
    assert "topic_post_id = _resolve_thread_root_id(post)" in source
    assert "select(Post_topics).filter_by(post_id=topic_post_id)" in source


def test_comments_need_the_thread_root_topics(sqlite_engine):
    forum = MiniForum(sqlite_engine)
    rnd = forum.round()
    author, replier = forum.user("a"), forum.user("b")
    interest = forum.interest("climate")
    root = forum.post(author, rnd)
    forum.topic(root, interest)
    comment = forum.post(replier, rnd, parent=root)  # written directly: no topics of its own
    svc = build_services(sqlite_engine, None, logging.getLogger("t")).interest_service
    assert svc.get_post_topics({"post_id": comment}) == [interest]
    assert svc.get_post_topics_name({"post_id": comment}) == ["climate"]
