# Recorded feeds (F10)

Fixtures for the feed reader tests: no network in CI. They are **crafted**, not recorded from live sites: the laptop of the
development environment was not used to fetch real feeds, and the reference repositories ship no recorded feed (their tests
build the responses in the test itself, as `test_feed_reader_json.py` does). Each file has the shape the reference reader
meets (RSS 2.0 with `media:content`, Atom, a Reddit listing JSON, a Reddit Atom feed of images, an article page with
Open Graph metadata). `tests/support/recorded_feeds.py` maps URLs to these files and answers `requests.get`.
