"""News, image and share actions of the agents (F10): ``NEWS``, ``IMAGE_POST``, ``COMMENT_IMAGE`` and ``SHARE``.

They are what the reference agent does with ``/news`` (a link shared with a comment, or an article saved without a
post), ``/image_post``, ``/comment_image`` and ``/share``: the generator collects them as the other writes and the
server writes them in the round of the batch (the only writer is ``apply_actions``, Q-16).

The feeds are read by the client (the reference stores the date of the fetch, ``YYYYMMDD``, as ``fetched_on``); on the
server an article and a website are fetched in a round, so the processor writes the round of the batch (DV-17).
"""

from YForum.YServer.action_processors.base_processor import (
    ActionContext,
    ActionResult,
    BaseActionProcessor,
)

NEWS_KEYS = (
    "tweet",
    "emotions",
    "hashtags",
    "mentions",
    "title",
    "summary",
    "link",
    "publisher",
    "rss",
    "leaning",
    "country",
    "language",
    "category",
    "image_url",
    "topics",
    "is_share_link",
    "article_id",
)


class NewsProcessor(BaseActionProcessor):
    action_type = "NEWS"

    def validate(self, action) -> bool:
        payload = action.payload
        return bool(payload.get("link")) and bool(payload.get("rss") is not None)

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        body = {key: payload[key] for key in NEWS_KEYS if key in payload}
        body.setdefault("tweet", "")
        for key in ("emotions", "hashtags", "mentions"):
            body[key] = body.get(key) or []
        body.update(user_id=action.agent_id, tid=context.current_round_id)
        body["fetched_on"] = context.current_round_id
        return self.run(
            action,
            context,
            lambda: self.services.news_service.comment_news(body),
            "post_id",
            "article_id",
        )


class ImagePostProcessor(BaseActionProcessor):
    action_type = "IMAGE_POST"

    def validate(self, action) -> bool:
        return bool(action.payload.get("image_url")) and bool(action.payload.get("tweet"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.image_service.create_image_post(
                {
                    "user_id": action.agent_id,
                    "tweet": payload.get("tweet"),
                    "image_url": payload.get("image_url"),
                    "image_description": payload.get("image_description", ""),
                    "emotions": payload.get("emotions") or [],
                    "hashtags": payload.get("hashtags") or [],
                    "mentions": payload.get("mentions") or [],
                    "topics": payload.get("topics") or [],
                    "tid": context.current_round_id,
                }
            ),
            "post_id",
            "image_post_id",
        )


class CommentImageProcessor(BaseActionProcessor):
    action_type = "COMMENT_IMAGE"

    def validate(self, action) -> bool:
        return bool(action.payload.get("image_url")) and bool(action.payload.get("text"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        return self.run(
            action,
            context,
            lambda: self.services.image_service.comment_image(
                {
                    "user_id": action.agent_id,
                    "text": payload.get("text"),
                    "emotions": payload.get("emotions") or [],
                    "hashtags": payload.get("hashtags") or [],
                    "tid": context.current_round_id,
                    "image_url": payload.get("image_url"),
                    "image_description": payload.get("image_description") or "",
                    "article_id": payload.get("article_id"),
                }
            ),
        )


class ShareProcessor(BaseActionProcessor):
    action_type = "SHARE"

    def validate(self, action) -> bool:
        return bool(action.payload.get("post_id"))

    def process(self, action, context: ActionContext) -> ActionResult:
        payload = action.payload
        body = {
            "user_id": action.agent_id,
            "post_id": payload.get("post_id"),
            "text": payload.get("text") or "",
            "emotions": payload.get("emotions") or [],
            "hashtags": payload.get("hashtags") or [],
            "mentions": payload.get("mentions") or [],
            "tid": context.current_round_id,
        }
        for key in ("crosspost", "crosspost_to"):
            if key in payload:
                body[key] = payload[key]
        return self.run(action, context, lambda: self.services.news_service.share(body), "id")
