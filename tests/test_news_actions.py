"""F10: NEWS / IMAGE_POST / COMMENT_IMAGE / SHARE through ``apply_actions``: ids, article id hint, no duplicate and no lost post."""

import pytest

from tests.test_action_router import make_users, server  # noqa: F401  (fixture)
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YClient.llm_agent.http_shim import article_id_for

pytestmark = pytest.mark.unit

LINK = "https://news.example.org/2026/budget"
RSS = "https://news.example.org/rss.xml"


def news(text, link=LINK, **extra):
    payload = {
        "tweet": text,
        "title": "Council approves the city budget",
        "summary": "The council voted.",
        "link": link,
        "publisher": "Example World",
        "rss": RSS,
        "leaning": "center",
        "country": "US",
        "language": "en",
        "category": "world",
        "article_id": article_id_for(RSS, link),
    }
    payload.update(extra)
    return payload


def test_news_creates_the_article_with_the_id_the_client_computed(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions("c1", [ActionDTO(users["ann"], "NEWS", news("Big news"))])
    assert results[0].success and results[0].new_ids
    assert results[0].metadata["article_id"] == article_id_for(RSS, LINK)
    post_id = results[0].metadata["post_id"]
    assert server.get_article({"post_id": post_id})["title"] == "Council approves the city budget"


def test_two_agents_sharing_one_article_make_two_posts_and_one_article(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions(
        "c1",
        [
            ActionDTO(users["ann"], "NEWS", news("First take")),
            ActionDTO(users["ben"], "NEWS", news("Second take")),
        ],
    )
    assert [r.success for r in results] == [True, True]
    ids = {r.metadata["post_id"] for r in results}
    assert len(ids) == 2
    assert {r.metadata["article_id"] for r in results} == {article_id_for(RSS, LINK)}


def test_the_same_agent_sharing_the_same_link_twice_in_a_round_is_suppressed(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions(
        "c1",
        [
            ActionDTO(users["ann"], "NEWS", news("Once", is_share_link=True)),
            ActionDTO(users["ann"], "NEWS", news("Twice", is_share_link=True)),
            ActionDTO(users["ben"], "NEWS", news("Other agent", is_share_link=True)),
        ],
    )
    assert [r.success for r in results] == [True, True, True]
    # the second call answers the post of the first (no double post); another agent still posts
    assert results[1].metadata["post_id"] == results[0].metadata["post_id"]
    assert results[2].metadata["post_id"] != results[0].metadata["post_id"]


def test_a_news_action_without_a_link_is_rejected(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions("c1", [ActionDTO(users["ann"], "NEWS", {"tweet": "x"})])
    assert not results[0].success


def test_image_post_and_comment_image(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions(
        "c1",
        [
            ActionDTO(
                users["ann"],
                "IMAGE_POST",
                {"tweet": "A cat", "image_url": "https://i.redd.it/cat123.jpg"},
            )
        ],
    )
    assert results[0].success
    post_id = results[0].metadata["post_id"]
    assert server.get_image_post({"post_id": post_id})
    comment = server.submit_actions(
        "c1",
        [
            ActionDTO(
                users["ben"],
                "COMMENT_IMAGE",
                {
                    "text": "Nice cat",
                    "image_url": "https://i.redd.it/cat123.jpg",
                    "post_id": post_id,
                },
            )
        ],
    )
    assert comment[0].success


def test_share_is_refused_without_federation(server):  # noqa: F811
    users = make_users(server)
    results = server.submit_actions(
        "c1", [ActionDTO(users["ann"], "SHARE", {"post_id": "x", "tweet": "s"})]
    )
    assert not results[0].success
