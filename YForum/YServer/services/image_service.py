# Provenance: adapted from YServerReddit y_server/routes/image_post_management.py (commit efc237a).
# Changes: the routes /image_post and /get_image_post as methods of a service over a repository, without Flask; identifiers are UUID strings (D-1); the answers with a failure status in the body keep the reference body; the topic of a post of an image that has none is the community (subreddit) of the image, as in the reference
"""Image service (F10): posts backed by a standalone image (``/image_post``, ``/get_image_post``) and comments on images (``/comment_image``).

``/image_post`` reuses the ``image_posts`` row with the same URL (marking it used and filling an empty description) or
creates it; the topics of the post are the ones the client sends, else the community of the image. ``/comment_image``
writes the ``images`` row of the URL when it is missing and a post that carries it.
"""

from typing import Any, Dict

from YForum.hashtag_text import normalize_hashtag
from YForum.ids import new_id_for
from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.news_service import module_enabled
from YForum.YServer.services.text_guard import prompt_scaffold_body, sanitize_generated_text


class ImageService:
    def __init__(self, services):
        self.news = services.news_repo
        self.posts = services.post_repo
        self.users = services.user_repo
        self.interests = services.interest_repo
        self.config = services.config
        self._services = services

    def _require_module(self, module: str) -> None:
        if not module_enabled(self.config, module):
            raise InvalidRequest(f"module {module} is not enabled", 404)

    def _post_service(self):
        return self._services.post_service

    # ----------------------------------------------------------------- /image_post

    def create_image_post(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module("image_post")
        account_id = require_key(data, "user_id")
        text = str(data.get("tweet", "")).strip().strip('"')
        image_url = require_key(data, "image_url")
        image_description = data.get("image_description", "")
        emotions = data.get("emotions", [])
        hashtags = data.get("hashtags", [])
        mentions = data.get("mentions", [])
        topics = list(data.get("topics") or [])
        tid = require_id(require_key(data, "tid"), "tid")

        if len(text) < 3:
            return {"status": 400, "error": "empty_post"}
        user = self.users.get_user(account_id) if is_id(account_id) else None
        if user is None:
            return {"status": 404, "error": "User not found"}

        image_post = self.news.image_post_by_url(image_url)
        if image_post is None:
            image_post_id = self.news.create_image_post(
                dict(url=image_url, description=image_description, used=True)
            )
            subreddit = ""
        else:
            image_post_id = image_post["id"]
            values = {"used": True}
            if image_description and not image_post.get("description"):
                values["description"] = image_description
            self.news.update_image_post(image_post_id, values)
            subreddit = str(image_post.get("subreddit") or "").strip()
        if not topics and subreddit:
            topics = [subreddit]

        post_id = new_id_for("post")
        self.posts.create_post(
            dict(
                id=post_id,
                tweet=text,
                round=tid,
                user_id=user["id"],
                comment_to=NO_VALUE,
                thread_id=post_id,
                image_post_id=image_post_id,
            )
        )
        service = self._post_service()
        service._annotate_emotions(post_id, emotions)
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
        if topics:
            sentiment = service._sentiment(text)
            for topic in topics:
                if len(topic) < 1:
                    continue
                topic_id = self.interests.ensure_interest(topic)
                self.posts.add_post_topic(post_id, topic_id)
                if sentiment is not None:
                    service._sentiment_row(post_id, user["id"], tid, topic_id, sentiment, is_post=1)
        return {"status": 200, "post_id": post_id, "image_post_id": image_post_id}

    def get_image_post(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self._require_module("image_post")
        post_id = require_key(data, "post_id")
        post = self.posts.get_post(post_id) if is_id(post_id) else None
        if post is None or post.get("image_post_id") is None:
            return {"status": 404, "error": "Image post not found"}
        image_post = self.news.get_image_post(post["image_post_id"])
        if image_post is None:
            return {"status": 404, "error": "Image not found"}
        return {
            "status": 200,
            "image_url": image_post["url"],
            "description": image_post["description"],
        }

    # --------------------------------------------------------------- /comment_image

    def comment_image(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/comment_image`` (YServerReddit ``image_management.py``): a post that comments an image."""
        self._require_module("image")
        account_id = require_key(data, "user_id")
        raw = require_key(data, "text")
        if not isinstance(raw, str):
            raise InvalidRequest("text must be a string", 500)
        text = sanitize_generated_text(raw.strip('"'))
        if not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("text"))
        emotions = require_key(data, "emotions")
        hashtags = require_key(data, "hashtags")
        tid = require_id(require_key(data, "tid"), "tid")
        image_url = require_key(data, "image_url")
        image_description = require_key(data, "image_description")
        article_id = data.get("article_id")
        if not is_id(article_id) or self.news.get_article(article_id) is None:
            article_id = None  # the reference keeps any integer; here an article that does not exist is no article (DV-16)

        user = self.users.get_user(account_id) if is_id(account_id) else None
        if user is None:
            raise InvalidRequest("user not found", 500)

        image = self.news.image_by_url(image_url)
        if image is None:
            image_id = self.news.create_image(
                dict(url=image_url, description=image_description, article_id=article_id)
            )
        else:
            image_id = image["id"]

        post_id = new_id_for("post")
        self.posts.create_post(
            dict(
                id=post_id,
                tweet=text,
                round=tid,
                user_id=user["id"],
                image_id=image_id,
                comment_to=NO_VALUE,
                thread_id=post_id,
            )
        )
        service = self._post_service()
        service._annotate_toxicity(post_id, text)
        # the reference writes a sentiment row with topic -1, which has no interest behind it (DV-16): not written here
        service._annotate_emotions(post_id, emotions)
        for tag in hashtags:
            tag = normalize_hashtag(tag)
            if len(tag) < 1:
                continue
            self.posts.link_hashtag(post_id, tag)
        return {"status": 200}
