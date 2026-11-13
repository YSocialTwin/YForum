"""Runs the feed reader of the REFERENCE client (YClientReddit ``y_client.news_feeds``) on the recorded feeds and prints what it stored.

``python tools/ref_feed_worker.py <YClientReddit folder> <feeds.json> <folder for the database>``: the answers of the network
are those of ``tests/support/recorded_feeds.py`` (no network), the output is the JSON of the websites and the articles
(without the dates of the fetch), for ``tests/test_news_feeds_differential.py``.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class Patcher:
    def setattr(self, target, name, value):
        setattr(target, name, value)


def main(ref_client: str, feeds_file: str, folder: str) -> None:
    sys.path.insert(0, ref_client)
    sys.path.insert(0, str(REPO))
    import logging

    logging.disable(logging.CRITICAL)
    from tests.support import recorded_feeds
    from y_client import content_store
    from y_client.news_feeds import feed_reader, image_feed_reader, url_reader
    from y_client.news_feeds.feed_reader import Feeds

    recorded_feeds.install(Patcher(), modules=(feed_reader, image_feed_reader, url_reader))
    content_store.initialize_client_db(db_path=str(Path(folder) / "ref_content.db"))
    feeds = Feeds()
    for fdef in json.loads(Path(feeds_file).read_text()):
        feeds.add_feed(
            name=fdef.get("name", ""),
            url_feed=fdef.get("feed_url", ""),
            category=fdef.get("category", ""),
            leaning=fdef.get("leaning", ""),
            language=fdef.get("language", "en"),
            country=fdef.get("country", ""),
            fetch_images_from_url=fdef.get("fetch_images_from_url", False),
            fetch_images_timeout=fdef.get("fetch_images_timeout", 10),
        )
    for feed in feeds.feeds:
        feed.read_feed()
    session = content_store.get_session()
    sites = {w.id: w for w in session.query(content_store.Websites).all()}
    out = {
        "websites": [
            [w.name, w.rss, w.country, w.language, w.leaning, w.category] for w in sites.values()
        ],
        "articles": [
            [sites[a.website_id].name, a.title, a.summary, a.link]
            for a in session.query(content_store.Articles).order_by(content_store.Articles.id).all()
        ],
    }
    print("JSON:" + json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:4])
