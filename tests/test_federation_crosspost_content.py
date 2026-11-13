"""P13: with crosspost.content including "news" the content of a post about an article carries the article link (forum).

Port of ``YServerReddit/tests/federation_crosspost_content_impl.py``. Skipped without the SDK."""

import pytest

from tests.support import federation_sdk

federation_sdk.require()

from tests.support.federation_host import Forum  # noqa: E402
from YForum.YServer.classes.models import NO_VALUE, Articles, Post, Websites  # noqa: E402
from YForum.YServer.federation.adapter import YForumAdapter  # noqa: E402

pytestmark = pytest.mark.unit


def content_of(tmp_path, policy):
    forum = Forum(tmp_path)
    a = YForumAdapter(
        "forum", 1, host=forum.server, accounts={"g1": forum.users[1]}, crosspost_content=policy
    )
    rid = forum.server.current_round_id
    with forum.session() as s:
        site = Websites(
            name="w",
            rss="https://example.org/rss",
            leaning="neutral",
            category="x",
            last_fetched=rid,
            language="en",
            country="US",
        )
        s.add(site)
        s.flush()
        art = Articles(
            title="t",
            summary="s",
            website_id=site.id,
            link="https://example.org/story",
            fetched_on=rid,
        )
        s.add(art)
        s.flush()
        news = Post(
            tweet="headline without url",
            round=rid,
            user_id=forum.users[1],
            news_id=art.id,
            comment_to=NO_VALUE,
        )
        plain = Post(tweet="no article", round=rid, user_id=forum.users[1], comment_to=NO_VALUE)
        s.add_all([news, plain])
        s.commit()
        return a._content(s, news), a._content(s, plain)


def test_the_link_travels_only_when_the_policy_asks_for_news(tmp_path):
    news, plain = content_of(tmp_path, ["news"])
    assert news["link"] == "https://example.org/story" and "link" not in plain


@pytest.mark.parametrize("policy", [None, ["all"], ["images"], ["own_content"]])
def test_without_news_the_message_is_unchanged(tmp_path, policy):
    news, plain = content_of(tmp_path, policy)
    assert "link" not in news and "link" not in plain


def test_an_invalid_policy_is_refused(tmp_path):
    with pytest.raises(ValueError):
        YForumAdapter("forum", 1, crosspost_content=["video"])
