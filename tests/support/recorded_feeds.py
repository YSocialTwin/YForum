"""Answers of the network for the feed reader tests: the recorded feeds of ``tests/fixtures/feeds`` (no network in CI).

``install(monkeypatch)`` replaces ``requests.get``/``requests.head`` in the copied feed modules and ``feedparser.parse`` of a
URL by a lookup in ``ROUTES``: a URL that is not listed answers 404 (and ``feedparser.parse`` of a URL an empty, bozo
feed), so a test that reaches for a site that is not recorded fails instead of going out. The fixtures are crafted from the
shapes the reference reader meets (see ``tests/fixtures/feeds/README.md``).
"""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List, Optional

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "feeds"

# an image file of the size the downloader accepts (it drops images of less than 8 KiB)
IMAGE_BYTES = b"\xff\xd8\xff" + b"0" * 9000

ROUTES: Dict[str, dict] = {
    "https://news.example.org/rss.xml": {"file": "world.rss.xml", "type": "application/rss+xml"},
    "https://politics.example.org/feed": {
        "file": "politics.atom.xml",
        "type": "application/atom+xml",
    },
    "https://www.reddit.com/r/politics/new.json?limit=100": {
        "file": "r_politics_new.json",
        "type": "application/json",
    },
    "https://www.reddit.com/r/pics.rss": {
        "file": "r_pics.atom.xml",
        "type": "application/atom+xml",
    },
    "https://news.example.org/2026/budget": {"file": "article_budget.html", "type": "text/html"},
    "https://i.redd.it/cat123.jpg": {"bytes": IMAGE_BYTES, "type": "image/jpeg"},
}


class Response:
    def __init__(self, status: int = 200, text: str = "", content: bytes = b"", headers=None):
        self.status_code = status
        self.text = text
        self.content = content or text.encode("utf-8")
        self.headers = headers or {}
        self.url = ""

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int = 8192):
        for start in range(0, len(self.content), chunk_size):
            yield self.content[start : start + chunk_size]

    def json(self):
        return json.loads(self.text)


class Network:
    """The recorded answers and the requests made (for the assertions)."""

    def __init__(self, routes: Optional[Dict[str, dict]] = None):
        self.routes = dict(ROUTES if routes is None else routes)
        self.requests: List[str] = []

    def get(self, url, *args, **kwargs):
        self.requests.append(url)
        entry = self.routes.get(url)
        if entry is None:
            return Response(404, headers={"Content-Type": "text/plain"})
        headers = {"Content-Type": entry.get("type", "text/plain")}
        if "bytes" in entry:
            return Response(200, content=entry["bytes"], headers=headers)
        return Response(
            200, text=(FIXTURES / entry["file"]).read_text(encoding="utf-8"), headers=headers
        )

    def head(self, url, *args, **kwargs):
        self.requests.append(url)
        return Response(404)


def install(monkeypatch, routes: Optional[Dict[str, dict]] = None, modules=None) -> Network:
    """Patch the feed modules (those of YForum, or ``modules``: the ones of the reference in ``tools/ref_feed_worker.py``)."""
    network = Network(routes)
    import feedparser

    if modules is None:
        from YForum.YClient.news_feeds import feed_reader, image_feed_reader, url_reader

        modules = (feed_reader, image_feed_reader, url_reader)
    feed_reader = modules[0]
    for module in modules:
        monkeypatch.setattr(module.requests, "get", network.get)
        monkeypatch.setattr(module.requests, "head", network.head)
    real_parse = feedparser.parse

    def parse(source, *args, **kwargs):
        if isinstance(source, str) and source.startswith(("http://", "https://")):
            network.requests.append(source)
            return SimpleNamespace(bozo=True, bozo_exception="no network", entries=[])
        return real_parse(source, *args, **kwargs)

    monkeypatch.setattr(feed_reader.feedparser, "parse", parse)
    return network
