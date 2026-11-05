"""F10: the feed reader of YForum reads the recorded feeds as the reference client does (same websites, same articles in the same order)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support import recorded_feeds
from YForum.YClient import content_store
from YForum.YClient.news_feeds.feed_service import FeedService

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parent.parent
REF_CLIENT = Path(os.environ.get("YFORUM_REF_ROOT", str(REPO.parent))) / "YClientReddit"


def test_websites_and_articles_equal_to_the_reference(tmp_path, monkeypatch):
    if not (REF_CLIENT / "y_client").is_dir():
        pytest.skip("the reference YClientReddit is not checked out (set YFORUM_REF_ROOT)")
    feeds_file = str(recorded_feeds.FIXTURES / "feeds.json")
    done = subprocess.run(
        [
            sys.executable,
            str(REPO / "tools" / "ref_feed_worker.py"),
            str(REF_CLIENT),
            feeds_file,
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(tmp_path),
    )
    assert done.returncode == 0, done.stderr[-2000:]
    line = [row for row in done.stdout.splitlines() if row.startswith("JSON:")][-1]
    expected = json.loads(line[5:])

    recorded_feeds.install(monkeypatch)
    ours = tmp_path / "ours"
    ours.mkdir()
    content_store.initialize_content_store(data_base_path=str(ours))
    FeedService(sleep=lambda seconds: None).load_feeds(feeds_file)
    session = content_store.get_session()
    sites = {w.id: w for w in session.query(content_store.Websites).all()}
    got = {
        "websites": [
            [w.name, w.rss, w.country, w.language, w.leaning, w.category] for w in sites.values()
        ],
        "articles": [
            [sites[a.website_id].name, a.title, a.summary, a.link]
            for a in session.query(content_store.Articles).order_by(content_store.Articles.id).all()
        ],
    }
    assert len(expected["articles"]) == 8
    assert got == expected
