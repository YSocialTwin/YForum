# Provenance: adapted from YClientReddit y_client/clients/client_web.py (commit 7339e56).
# Changes: the feed loading (``load_feeds``), the loading of articles from a list of URLs (``load_news_from_urls``) and the population of the image posts from the subreddit feeds (``_ensure_images_populated``: ``is_nsfw`` and ``extract_image_url`` verbatim) are functions of the feed service of the client; the waits between feeds go through ``sleep`` so that a test does not wait; the content store is YForum.YClient.content_store; the images are annotated with the vision model of the experiment (``llm_v``)
"""Feed service of the client (F10): the news feeds, the lists of URLs and the image feeds fill the content store.

The reference client does this at start (``load_feeds`` for ``rss_feeds.json``, ``load_news_from_urls``,
``_ensure_images_populated`` for ``image_feeds.json``); here it is a service that the simulator calls when the
experiment has news or images in its action mix. The reading itself is the copied ``news_feeds`` package; nothing here
touches the server (the articles and images reach it when an agent shares them, as in the reference).
"""

import datetime
import json
import logging
import os
import random
import re
import time
import traceback
from pathlib import Path
from typing import Callable, Optional

from YForum.YClient import content_store
from YForum.YClient.news_feeds.feed_reader import Feeds, parse_feed_with_retry
from YForum.YClient.news_feeds.image_feed_reader import (
    IMAGE_STORAGE_DIR,
    annotate_pending_images,
    download_image_checked,
    extract_high_res_url,
    generate_filename,
)

IMAGE_EXTENSIONS = r"\.(jpg|jpeg|png|gif|webp)(\?.*)?$"


def is_nsfw(entry) -> bool:
    """Check if RSS entry is NSFW."""
    if hasattr(entry, "over_18") and entry.over_18:
        return True
    if hasattr(entry, "tags"):
        for tag in entry.tags:
            if hasattr(tag, "term") and tag.term.lower() in ["nsfw", "over_18"]:
                return True
    title = entry.title.lower() if hasattr(entry, "title") else ""
    if "[nsfw]" in title or "(nsfw)" in title:
        return True
    return False


def extract_image_url(entry):
    """Extract image URL from RSS entry, preserving signed params for Reddit preview URLs."""
    candidates = []

    if hasattr(entry, "link"):
        if re.search(IMAGE_EXTENSIONS, entry.link, re.IGNORECASE):
            url = entry.link
            if "preview.redd.it" not in url and "external-preview" not in url:
                url = url.split("?")[0]
            candidates.append(url)

    if hasattr(entry, "media_content"):
        for media in entry.media_content:
            if "url" in media and re.search(IMAGE_EXTENSIONS, media["url"], re.IGNORECASE):
                url = media["url"]
                if "preview.redd.it" not in url and "external-preview" not in url:
                    url = url.split("?")[0]
                candidates.append(url)

    if hasattr(entry, "media_thumbnail"):
        for thumb in entry.media_thumbnail:
            if "url" in thumb:
                candidates.append(thumb["url"])

    if hasattr(entry, "summary"):
        img_match = re.search(r'<img[^>]+src="([^"]+)"', entry.summary)
        if img_match:
            url = img_match.group(1).replace("&amp;", "&")
            candidates.append(url)

    if not candidates:
        return None

    # Avoid tiny thumbnails (thumbs.redditmedia.com) when possible.
    non_thumb_candidates = [
        u for u in candidates if "thumbs.redditmedia.com" not in u
    ] or candidates

    # Prefer direct/fullsize domains first.
    preferred_domains = ["i.redd.it", "imgur.com", "i.imgur.com"]
    for url in non_thumb_candidates:
        if any(domain in url for domain in preferred_domains):
            return url

    for url in non_thumb_candidates:
        if "preview.redd.it" in url and "?" in url:
            return url

    # If all we found are thumbnails, skip this entry entirely.
    if all("thumbs.redditmedia.com" in u for u in candidates):
        return None

    return non_thumb_candidates[0]


class FeedService:
    """Loads feeds, URLs and image feeds into the content store."""

    def __init__(self, sleep: Callable[[float], None] = time.sleep):
        self.sleep = sleep
        self.feed = Feeds()

    def load_feeds(self, filename) -> bool:
        """The feeds of a JSON file are added to the store and read; ``False`` when no article was found."""
        try:
            logging.info(f"Loading RSS feed definitions from {filename}...")
            with open(filename, "r") as f:
                data = json.load(f)
            logging.info(f"Found {len(data)} feed definitions in file")

            for fdef in data:
                self.feed.add_feed(
                    name=fdef.get("name", ""),
                    url_feed=fdef.get("feed_url", ""),
                    category=fdef.get("category", ""),
                    leaning=fdef.get("leaning", ""),
                    language=fdef.get("language", "en"),
                    country=fdef.get("country", ""),
                    fetch_images_from_url=fdef.get("fetch_images_from_url", False),
                    fetch_images_timeout=fdef.get("fetch_images_timeout", 10),
                )

            total_stats = {
                "total_feeds": len(self.feed.feeds),
                "successful_feeds": 0,
                "total_articles": 0,
                "feeds_with_articles": 0,
            }
            logging.info("====== RSS Feed Processing ======")
            logging.info(f"Processing {len(self.feed.feeds)} feeds...")

            # Rate limiting for Reddit RSS feeds (~5-7 seconds between requests)
            for i, feed in enumerate(self.feed.feeds):
                if i > 0:  # Don't delay before first feed
                    delay = 5.0 + random.uniform(0, 2)  # 5-7 second jitter
                    logging.info(f"Rate limiting: waiting {delay:.1f}s before next feed...")
                    self.sleep(delay)

                initial_article_count = len(feed.news)
                feed.read_feed()
                articles_found = len(feed.news) - initial_article_count
                if articles_found > 0:
                    total_stats["feeds_with_articles"] += 1
                    total_stats["total_articles"] += articles_found
                    total_stats["successful_feeds"] += 1

            logging.info("====== RSS Feed Processing Summary ======")
            logging.info(f"Total feeds processed: {total_stats['total_feeds']}")
            logging.info(f"Successful feeds: {total_stats['successful_feeds']}")
            logging.info(f"Feeds with articles: {total_stats['feeds_with_articles']}")
            logging.info(f"Total articles collected: {total_stats['total_articles']}")

            if total_stats["total_articles"] == 0:
                logging.warning("No articles were found in any feeds!")
                return False
            return True
        except Exception as e:
            logging.error(f"Error loading RSS feeds: {str(e)}")
            traceback.print_exc()
            return False

    def load_news_from_urls(self, urls_file, max_urls=1000) -> bool:
        """The articles behind a list of URLs (one per line, at most ``max_urls`` drawn at random) are added to the store."""
        try:
            logging.info(f"Loading URLs from file: {urls_file}")
            with open(urls_file, "r") as f:
                urls = [line.strip() for line in f if line.strip()]
            if not urls:
                logging.warning("No URLs found in the file.")
                return False
            if len(urls) > max_urls:
                logging.info(f"Sampling {max_urls} URLs from {len(urls)} available...")
                urls = random.sample(urls, min(max_urls, len(urls)))
            from YForum.YClient.news_feeds.url_reader import URLReader

            url_reader = URLReader(urls)
            stats = url_reader.process_urls()
            if stats.get("processed", 0) == 0:
                logging.warning("No articles were successfully processed from URLs!")
                return False
            logging.info(f"Articles processed from URLs: {stats['processed']}")
            return True
        except Exception as e:
            logging.error(f"Error loading news from URLs: {str(e)}")
            traceback.print_exc()
            return False

    def populate_images(
        self,
        data_base_path,
        engine=None,
        storage_path=None,
        annotator_factory: Optional[Callable[[], object]] = None,
    ) -> int:
        """The image posts are filled from ``image_feeds.json`` when the table is empty; returns the images added.

        ``storage_path`` is where the images are downloaded (default ``<data_base_path>/uploads/forum_feed_images``);
        the images are annotated with the vision model when ``annotator_factory`` gives an annotator.
        """
        engine = engine if engine is not None else content_store.get_engine()
        total_added = 0
        try:
            count = content_store.count_image_posts()
            if count > 0:
                logging.info(f"image_posts table already has {count} images, skipping population")
                return 0
            image_feeds_path = os.path.join(data_base_path, "image_feeds.json")
            if not os.path.exists(image_feeds_path):
                logging.info("No image_feeds.json found, skipping image population")
                return 0
            logging.info(f"image_posts table is empty, populating from {image_feeds_path}")
            with open(image_feeds_path) as f:
                feeds = json.load(f)

            timestamp = datetime.datetime.now().strftime("%Y%m%d")
            total_downloaded = 0
            storage_path = (
                Path(storage_path)
                if storage_path
                else Path(data_base_path) / "uploads" / "forum_feed_images"
            )
            storage_path.mkdir(parents=True, exist_ok=True)
            logging.info(f"Image storage directory: {storage_path}")

            for i, feed in enumerate(feeds):
                subreddit = feed.get("subreddit")
                if not subreddit:
                    continue
                if i > 0:  # Don't delay before first feed
                    delay = 5.0 + random.uniform(0, 2)  # 5-7 second jitter
                    logging.info(f"Rate limiting: waiting {delay:.1f}s before next image feed...")
                    self.sleep(delay)
                logging.info(f"Fetching images from r/{subreddit}...")
                try:
                    feed_url = f"https://www.reddit.com/r/{subreddit}.rss"
                    rss_feed, used_url, error = parse_feed_with_retry(
                        feed_url,
                        timeout=20,
                        max_retries=3,
                        backoff_seconds=2.0,
                        require_entries=True,
                    )
                    if not rss_feed:
                        logging.warning(f"Failed to fetch r/{subreddit}: {error}")
                        continue
                    if used_url and used_url != feed_url:
                        logging.info(f"Using fallback feed URL: {used_url}")
                    if hasattr(rss_feed, "bozo") and rss_feed.bozo:
                        logging.warning(
                            f"Warning: Feed might be malformed: {rss_feed.bozo_exception}"
                        )

                    added = 0
                    downloaded = 0
                    for entry in rss_feed.entries[:25]:
                        if is_nsfw(entry):
                            continue
                        image_url = extract_image_url(entry)
                        if not image_url:
                            continue
                        if content_store.image_post_exists(image_url):
                            continue
                        source_url = entry.link if hasattr(entry, "link") else None
                        high_res_url = None
                        if source_url:
                            high_res_url = extract_high_res_url(source_url, image_url)
                            # Small delay between Reddit API requests (1-2s)
                            self.sleep(1.0 + random.uniform(0, 1))
                        image_row = content_store.create_image_post(
                            url=image_url,
                            source_url=source_url,
                            title=entry.title[:300] if hasattr(entry, "title") else "",
                            subreddit=subreddit,
                            fetched_on=timestamp,
                            used=False,
                            high_res_url=high_res_url,
                        )
                        image_id = getattr(image_row, "id", None)
                        if image_id:
                            added += 1
                            download_url = high_res_url or image_url
                            filename = generate_filename(download_url, image_id)
                            filepath = storage_path / filename
                            relative_path = f"{IMAGE_STORAGE_DIR}/{filename}"
                            logging.info(f"  Downloading: {download_url[:60]}...")
                            ok, reason = download_image_checked(download_url, str(filepath))
                            if ok:
                                content_store.update_image_post_local_path(image_id, relative_path)
                                downloaded += 1
                                logging.info(f"    -> Saved to {relative_path}")
                            else:
                                logging.warning(f"    -> Download failed ({reason})")
                                # If we only got a tiny thumbnail, delete the row so it won't be selected for posts.
                                if reason == "too_small":
                                    content_store.delete_image_post(image_id)
                                    try:
                                        if filepath.exists():
                                            filepath.unlink()
                                    except Exception:
                                        pass
                    total_added += added
                    total_downloaded += downloaded
                    logging.info(
                        f"  Added {added} images from r/{subreddit}, downloaded {downloaded}"
                    )
                except Exception as e:
                    logging.warning(f"Error fetching r/{subreddit}: {e}")
                    continue

            logging.info(
                f"Image population complete: {total_added} images added, {total_downloaded} downloaded"
            )
            # Annotate newly populated images with VLM descriptions
            if total_added > 0 and annotator_factory is not None:
                logging.info("Starting image annotation with VLM...")
                try:
                    annotated = annotate_pending_images(
                        annotator_factory(), batch_size=50, engine=engine
                    )
                    logging.info(f"Annotated {annotated} images with VLM descriptions")
                except Exception as e:
                    logging.error(f"Image annotation failed: {e}")
        except Exception as e:
            logging.warning(f"Error during image population: {e}")
            # Don't crash the client if image population fails
        return total_added


NEWS_ACTIONS = ("NEWS", "SHARE_LINK", "SHARE_IMAGE", "IMAGE")


def wants_content(config: dict) -> bool:
    """Does the action mix of the experiment have news or images (a positive likelihood)?"""
    likelihood = (config.get("simulation", {}) or {}).get("actions_likelihood", {}) or {}
    return any(float(likelihood.get(name, 0) or 0) > 0 for name in NEWS_ACTIONS)


def setup_content(config: dict, base_path, logger=None, sleep=time.sleep) -> bool:
    """Open the content store of the client and fill it from the feeds of the experiment; ``False`` when not needed.

    The feeds file is ``news.feeds_file`` or ``rss_feeds.json`` of the experiment folder, the URL list is
    ``news.urls_file`` (read instead of the feeds, with ``news.max_urls``), the image feeds are ``image_feeds.json`` of
    the experiment folder (``news.image_feeds``, on by default). Nothing here is fatal: a feed that fails leaves the
    store as it is, as in the reference.
    """
    if not wants_content(config):
        return False
    logger = logger or logging.getLogger(__name__)
    base_path = Path(base_path)
    news = config.get("news", {}) or {}
    content_store.initialize_content_store(data_base_path=str(base_path))
    service = FeedService(sleep=sleep)
    urls_file = news.get("urls_file")
    if urls_file:
        path = Path(urls_file) if Path(urls_file).is_absolute() else base_path / urls_file
        service.load_news_from_urls(str(path), max_urls=int(news.get("max_urls", 1000)))
    else:
        feeds_file = news.get("feeds_file")
        path = Path(feeds_file) if feeds_file else base_path / "rss_feeds.json"
        if not path.is_absolute() and feeds_file:
            path = base_path / feeds_file
        if path.exists():
            service.load_feeds(str(path))
        else:
            logger.info("No RSS feeds configured for this experiment (%s not found)", path.name)
    if news.get("image_feeds", True):
        servers = config.get("servers", {}) or {}
        agents_cfg = config.get("agents", {}) or {}

        def annotator():
            from YForum.YClient.annotator import Annotator

            return Annotator(
                config={
                    "url": servers.get("llm_v") or servers.get("llm", ""),
                    "api_key": servers.get("llm_v_api_key") or "NULL",
                    "model": (agents_cfg.get("llm_v_agent") or ["minicpm-v"])[0] or "minicpm-v",
                    "temperature": servers.get("llm_v_temperature", 0.5),
                    "max_tokens": int(servers.get("llm_v_max_tokens") or 300),
                }
            )

        service.populate_images(str(base_path), annotator_factory=annotator)
    return True
