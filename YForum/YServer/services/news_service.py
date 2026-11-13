# Provenance: adapted from YServerReddit y_server/routes/news_management.py (commit efc237a).
# Changes: the routes /news, /get_article, /get_article_by_title and /share as methods of a service over a repository, without Flask; identifiers are UUID strings (D-1); the answers with a failure status are InvalidRequest with the reference body; /get_article_by_title answers the id of the article (the reference reads a column that does not exist and answers 500, DV-15); /share answers 403 unless share_enabled or the federation lets the agents cross-post (as in the reference); the websites columns fetch_images_from_url and fetch_images_timeout exist (allowlist A-6), so /news works on the clean schema where the reference answers 500 (DV-15)
"""News service (F10): comments on news articles, the article of a post, shared posts.

``/news`` writes the website (by its RSS address), the article (by link and website), the image of the article when the
client sends one, and, when the text is not empty, the post that comments the article with its emotions, hashtags,
mentions and topics. ``is_share_link`` makes the call idempotent: the same user, round and article answer the post that
exists with ``message: duplicate_suppressed`` instead of a second post (the dedupe of links in the same round).
"""

from typing import Any, Dict

from YForum.hashtag_text import normalize_hashtag
from YForum.ids import new_id_for
from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.text_guard import prompt_scaffold_body, sanitize_generated_text

SHARE_DISABLED_BODY = {
    "status": 403,
    "message": "Sharing existing posts is disabled for forum experiments.",
}


def module_enabled(config, module: str) -> bool:
    """The optional modules of the reference (``news``, ``image``, ``image_post``): all on unless the configuration lists them."""
    modules = getattr(config, "modules", None)
    return modules is None or module in modules


class NewsService:
    def __init__(self, services):
        self.news = services.news_repo
        self.posts = services.post_repo
        self.users = services.user_repo
        self.interests = services.interest_repo
        self.config = services.config
        self._services = services

    def _post_service(self):
        return self._services.post_service

    def _require_module(self) -> None:
        if not module_enabled(self.config, "news"):
            raise InvalidRequest("module news is not enabled", 404)

    # ---------------------------------------------------------------------- /news

    def comment_news(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module()
        account_id = require_key(data, "user_id")
        raw = require_key(data, "tweet")
        if not isinstance(raw, str):
            raise InvalidRequest("tweet must be a string", 500)
        raw_text = raw.strip('"')
        text = sanitize_generated_text(raw_text)
        if raw_text.strip() and not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("tweet"))
        emotions = require_key(data, "emotions")
        hashtags = require_key(data, "hashtags")
        mentions = require_key(data, "mentions")
        tid = require_id(require_key(data, "tid"), "tid")
        title = require_key(data, "title")
        summary = require_key(data, "summary")
        link = require_key(data, "link")
        publisher = require_key(data, "publisher")
        rss = require_key(data, "rss")
        leaning = require_key(data, "leaning")
        country = require_key(data, "country")
        language = require_key(data, "language")
        category = require_key(data, "category")
        fetched_on = require_id(require_key(data, "fetched_on"), "fetched_on")

        user = self.users.get_user(account_id) if is_id(account_id) else None
        if user is None:
            raise InvalidRequest("user not found", 500)
        if self.config.extra.get("news_reference_schema_500"):
            # the reference selects the websites columns that the clean schema does not have (Q-3): always 500 (DV-15)
            raise InvalidRequest("websites columns missing in the reference schema", 500)

        website = self.news.website_by_rss(rss)
        if website is None:
            website_id = self.news.create_website(
                dict(
                    name=publisher,
                    rss=rss,
                    leaning=leaning,
                    category=category,
                    language=language,
                    country=country,
                    last_fetched=fetched_on,
                )
            )
        else:
            website_id = website["id"]

        article = self.news.article_by_link(link, website_id)
        if article is None:
            values = dict(
                title=title,
                summary=summary,
                link=link,
                website_id=website_id,
                fetched_on=fetched_on,
            )
            hint = data.get("article_id")
            if is_id(hint) and self.news.get_article(hint) is None:
                # the batched client answers the article id before the server has written it: it names the id (DV-17)
                values["id"] = hint
            article_id = self.news.create_article(values)
        else:
            article_id = article["id"]

        image_id = self._image_of(article_id, data.get("image_url"))

        post_id = None
        if len(text) > 0:
            if data.get("is_share_link"):
                existing = self.news.news_post_of(user["id"], tid, article_id)
                if existing is not None:
                    return {
                        "status": 200,
                        "article_id": article_id,
                        "post_id": existing["id"],
                        "message": "duplicate_suppressed",
                    }
            post_id = new_id_for("post")
            self.posts.create_post(
                dict(
                    id=post_id,
                    tweet=text,
                    round=tid,
                    user_id=user["id"],
                    comment_to=NO_VALUE,
                    thread_id=post_id,
                    news_id=article_id,
                    image_id=image_id,
                )
            )
            self._annotations(post_id, tid, user["id"], emotions, hashtags, mentions)

        if post_id is not None and "topics" in data:
            self._post_service()._annotate_toxicity(post_id, text)
            sentiment = self._post_service()._sentiment(text)
            for topic in data["topics"]:
                if len(topic) < 1:
                    continue
                topic_id = self.interests.ensure_interest(topic)
                self.news.link_article_topic(article_id, topic_id)
                self.posts.add_post_topic(post_id, topic_id)
                if sentiment is not None:
                    self._post_service()._sentiment_row(
                        post_id, user["id"], tid, topic_id, sentiment, is_post=1
                    )

        response: Dict[str, Any] = {"status": 200, "article_id": article_id}
        if post_id is not None:
            response["post_id"] = post_id
        return response

    def _image_of(self, article_id: str, image_url):
        """The image row of the article: the one it has, else the one with the same URL, else a new one."""
        existing = self.news.image_of_article(article_id)
        if image_url:
            if existing is not None:
                return existing["id"]
            by_url = self.news.image_by_url(image_url)
            if by_url is not None:
                return by_url["id"]
            return self.news.create_image(dict(url=image_url, article_id=article_id))
        return existing["id"] if existing is not None else None

    def _annotations(self, post_id, tid, user_id, emotions, hashtags, mentions) -> None:
        self._post_service()._annotate_emotions(post_id, emotions)
        for tag in hashtags:
            tag = normalize_hashtag(tag)
            if len(tag) < 3:
                continue
            self.posts.link_hashtag(post_id, tag)
        for mention in mentions:
            if len(mention) < 1:
                continue
            target = self.users.find_user(username=mention.strip("@"))
            if target is not None:
                self.posts.add_mention(target["id"], post_id, tid)

    # ------------------------------------------------------------ article lookups

    def article_by_title(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module()
        title = require_key(data, "title")
        article = self.news.article_by_title(title)
        if article is not None:
            if self.config.extra.get("news_reference_title_500"):
                raise InvalidRequest("article has no news_id (reference defect)", 500)
            return {"article_id": article["id"]}
        return {"status": 404}

    def get_article(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module()
        post_id = require_key(data, "post_id")
        post = self.posts.get_post(post_id) if is_id(post_id) else None
        if post is None:
            raise InvalidRequest("post not found", 500)
        article = self.news.get_article(post.get("news_id"))
        if article is not None:
            return {"summary": article["summary"], "title": article["title"]}
        return {"status": 404}

    # ---------------------------------------------------------------------- /share

    def share_allowed(self) -> bool:
        if self.config.extra.get("share_enabled"):
            return True
        adapter = self.config.extra.get("federation_adapter")
        return adapter is not None and getattr(adapter, "crosspost_mode", None) == "agent_action"

    def share(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module()
        if not self.share_allowed():
            raise InvalidRequest("sharing disabled", 403, dict(SHARE_DISABLED_BODY))
        account_id = require_key(data, "user_id")
        post_id = require_key(data, "post_id")
        raw = require_key(data, "text")
        text = raw.strip('"') if isinstance(raw, str) else ""
        emotions = require_key(data, "emotions")
        hashtags = require_key(data, "hashtags")
        mentions = require_key(data, "mentions")
        tid = require_id(require_key(data, "tid"), "tid")
        user = self.users.get_user(account_id) if is_id(account_id) else None
        original = self.posts.get_post(post_id) if is_id(post_id) else None
        if user is None or original is None:
            raise InvalidRequest("user or post not found", 500)

        existing = self.news.share_of(user["id"], original["id"])
        if existing is not None:
            return {"status": 200, "message": "Already shared", "id": existing["id"]}

        new_post_id = new_id_for("post")
        self.posts.create_post(
            dict(
                id=new_post_id,
                tweet=text,
                round=tid,
                user_id=user["id"],
                comment_to=NO_VALUE,
                thread_id=new_post_id,
                shared_from=original["id"],
                news_id=original.get("news_id"),
            )
        )
        adapter = self.config.extra.get("federation_adapter")
        if data.get("crosspost") and adapter is not None:
            targets = data.get("crosspost_to")
            if isinstance(targets, list):
                adapter.mark_for_export(new_post_id, targets)
            else:
                adapter.mark_for_export(new_post_id)

        service = self._post_service()
        service._annotate_toxicity(new_post_id, text)
        sentiment = service._sentiment(text)
        parent_rows = self.posts.get_sentiment_rows(original["id"])
        parent = ""
        if parent_rows:
            compound = parent_rows[0]["compound"]
            parent = "pos" if compound > 0.05 else "neg" if compound < -0.05 else "neu"
        for topic_id in self.posts.get_post_topic_ids(original["id"]):
            if sentiment is not None:
                service._sentiment_row(
                    new_post_id,
                    user["id"],
                    tid,
                    topic_id,
                    sentiment,
                    sentiment_parent=parent,
                    is_post=1,
                )
        self._annotations_share(new_post_id, tid, emotions, hashtags, mentions)
        return {"status": 200}

    def _annotations_share(self, post_id, tid, emotions, hashtags, mentions) -> None:
        self._post_service()._annotate_emotions(post_id, emotions)
        for tag in hashtags:
            tag = normalize_hashtag(tag)
            if len(tag) < 1:
                continue
            self.posts.link_hashtag(post_id, tag)
        for mention in mentions:
            if len(mention) < 1:
                continue
            target = self.users.find_user(username=mention.strip("@"))
            if target is not None:
                self.posts.add_mention(target["id"], post_id, tid)
