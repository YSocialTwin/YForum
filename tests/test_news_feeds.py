"""F10: the feed reader on recorded feeds (tests/fixtures/feeds): number and content of the articles and images, no network."""

import shutil

import pytest

from tests.support import recorded_feeds
from YForum.YClient import content_store
from YForum.YClient.news_feeds.feed_service import FeedService

pytestmark = pytest.mark.unit


@pytest.fixture
def store(tmp_path, monkeypatch):
    network = recorded_feeds.install(monkeypatch)
    content_store.initialize_content_store(data_base_path=str(tmp_path))
    service = FeedService(sleep=lambda seconds: None)
    yield service, network, tmp_path, content_store.get_session()


def test_load_feeds_counts_and_contents(store):
    service, network, _, session = store
    assert service.load_feeds(str(recorded_feeds.FIXTURES / "feeds.json")) is True
    sites = [w.name for w in session.query(content_store.Websites).all()]
    assert sites == ["Example World", "Example Politics", "Reddit Politics"]
    links = [a.link for a in session.query(content_store.Articles).all()]
    # the duplicate link of the RSS feed and the reddit thread-only link are not stored twice / at all
    assert len(links) == len(set(links)) == 8
    assert "https://news.example.org/2026/budget" in links
    assert not any("reddit.com/r/" in link and "/comments/" in link for link in links)
    assert set(network.requests) <= set(recorded_feeds.ROUTES)


def test_unrecorded_url_is_not_reached(store):
    service, network, tmp_path, _ = store
    definition = tmp_path / "feeds.json"
    definition.write_text('[{"name": "Nowhere", "feed_url": "https://unrecorded.example.net/rss"}]')
    service.load_feeds(str(definition))
    assert set(network.requests) == {"https://unrecorded.example.net/rss"}


def test_populate_images_downloads_only_recorded_files(store):
    service, _, tmp_path, session = store
    shutil.copy(str(recorded_feeds.FIXTURES / "image_feeds.json"), str(tmp_path))
    assert service.populate_images(str(tmp_path)) == 2
    rows = {r.url: r for r in session.query(content_store.ImagePosts).all()}
    assert set(rows) == {"https://i.redd.it/cat123.jpg", "https://i.imgur.com/park789.jpg"}
    assert rows["https://i.redd.it/cat123.jpg"].local_path
    assert rows["https://i.imgur.com/park789.jpg"].local_path is None
    assert all(r.subreddit == "pics" for r in rows.values())


def test_load_feeds_twice_does_not_duplicate(store):
    service, _, _, session = store
    path = str(recorded_feeds.FIXTURES / "feeds.json")
    service.load_feeds(path)
    first = session.query(content_store.Articles).count()
    service.load_feeds(path)
    assert session.query(content_store.Articles).count() == first
