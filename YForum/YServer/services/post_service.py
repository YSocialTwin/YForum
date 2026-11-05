"""Post service: creation of posts and comments (routes ``/post`` and ``/comment`` of YServerReddit).

A post is its own thread root (``thread_id`` = its id, ``comment_to`` = ``'-1'``, Q-15); a comment points at its
parent and carries the thread root of the parent, resolved before it is written, so a comment never exists without a
valid root. ``client_action_id`` makes a comment idempotent per author, and ``dedupe_key`` collapses the same text on
the same parent in the same round; both answer with the id of the comment that already exists and ``deduped: true``.

Annotations follow the reference configuration: emotions, sentiment and toxicity are written only when their flag is
on (``ServiceConfig``). Sentiment (VADER) is computed in the request; toxicity goes to the annotation pool
(``YForum.YServer.annotation``), which writes the rows in arrival order before the batch is acknowledged. The answers carry the id of the row created
(``post_id``/``comment_id``): the reference hides the id of a post, the adapter of the traces removes it.
"""

from typing import Any, Dict, Optional

from YForum.hashtag_text import normalize_hashtag
from YForum.ids import new_id_for
from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.text_guard import (
    comment_dedupe_key,
    prompt_scaffold_body,
    sanitize_generated_text,
)

MAX_TEXT = 4000


def default_sentiment(text: str) -> Optional[Dict[str, float]]:
    """VADER polarity scores of a text (the reference function); ``None`` when nltk or its lexicon is unavailable."""
    from YForum.YServer.annotation import textual_data

    if not textual_data.vader_available():
        return None
    return textual_data.vader_sentiment(text)


def resolve_thread_root_id(repo, post: Optional[Dict[str, Any]]) -> Optional[str]:
    """Root of the thread of ``post``: its ``thread_id``, else the root found walking up ``comment_to``.

    ``None`` when the walk reaches a parent that does not exist (as in the reference); a cycle ends at the post where it
    closes, so the walk always terminates.
    """
    current, visited = post, set()
    while current is not None:
        current_id = current["id"]
        if current_id in visited:
            return current_id
        visited.add(current_id)
        if current.get("thread_id") not in (None, ""):
            return current["thread_id"]
        parent = current.get("comment_to")
        if parent in (None, "", NO_VALUE):
            return current_id
        current = repo.get_post(parent)
    return None


class PostService:
    def __init__(self, services):
        self.repo = services.post_repo
        self.users = services.user_repo
        self.config = services.config
        self.logger = services.logger
        self._services = services

    def _annotate_toxicity(self, post_id: str, text: str) -> None:
        annotator = getattr(self._services, "annotator", None)
        if annotator is not None and self.config.toxicity_annotation:
            annotator.submit_toxicity(post_id, text)

    # ------------------------------------------------------------------ helpers

    def _sentiment(self, text: str) -> Optional[Dict[str, float]]:
        if not self.config.sentiment_annotation:
            return None
        return (self.config.sentiment_fn or default_sentiment)(text)

    def _user(self, user_id: Any) -> Optional[Dict[str, Any]]:
        return self.users.get_user(user_id) if is_id(user_id) else None

    def _sentiment_row(self, post_id, user_id, tid, topic_id, sentiment, **flags) -> None:
        self.repo.add_post_sentiment(
            dict(
                post_id=post_id,
                user_id=user_id,
                pos=sentiment["pos"],
                neg=sentiment["neg"],
                neu=sentiment["neu"],
                compound=sentiment["compound"],
                round=tid,
                topic_id=topic_id,
                **flags,
            )
        )

    def _annotate_emotions(self, post_id: str, emotions) -> None:
        if not self.config.emotion_annotation:
            return
        for emotion in emotions:
            if len(emotion) < 1:
                continue
            self.repo.add_post_emotion(post_id, emotion)

    # ---------------------------------------------------------------------- post

    def create_post(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/post``: ``{"status": 200, "post_id": id}``; a scaffold or empty text is ``InvalidRequest(422)``."""
        account_id = require_key(data, "user_id")
        raw = require_key(data, "tweet")
        if not isinstance(raw, str):
            raise InvalidRequest("tweet must be a string", 500)
        text = raw.strip('"')
        emotions = data.get("emotions") or []
        hashtags = data.get("hashtags") or []
        mentions = data.get("mentions") or []
        topics = data.get("topics") or []
        tid = require_id(require_key(data, "tid"), "tid")

        text = sanitize_generated_text(text.strip("-"), max_len=MAX_TEXT)
        if not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("tweet"))
        user = self._user(account_id)
        if user is None:
            raise InvalidRequest("user not found", 500)
        topics = [require_id(topic, "topic") for topic in topics]

        post_id = new_id_for("post")
        self.repo.create_post(
            dict(
                id=post_id,
                tweet=text,
                round=tid,
                user_id=user["id"],
                comment_to=NO_VALUE,
                thread_id=post_id,
            )
        )
        # federation (opt-in): the agent or the person chose to cross-post this post; without a federation the field is ignored
        adapter = self.config.extra.get("federation_adapter")
        if data.get("crosspost") and adapter is not None:
            targets = data.get("crosspost_to")
            (
                adapter.mark_for_export(post_id, targets)
                if isinstance(targets, list)
                else adapter.mark_for_export(post_id)
            )
        self._annotate_toxicity(post_id, text)
        sentiment = self._sentiment(text)
        for topic_id in topics:
            self.repo.add_post_topic(post_id, topic_id)
            if sentiment is not None:
                self._sentiment_row(post_id, user["id"], tid, topic_id, sentiment, is_post=1)
        self._annotate_emotions(post_id, emotions)
        for tag in hashtags:
            tag = normalize_hashtag(tag)
            if len(tag) < 3:  # the reference ignores tags shorter than 3 characters on posts
                continue
            self.repo.link_hashtag(post_id, tag)
        for mention in mentions:
            if len(mention) < 1:
                continue
            target = self.users.find_user(username=mention.strip("@"))
            if target is not None and target["id"] != user["id"]:
                self.repo.add_mention(target["id"], post_id, tid)
            else:
                text = text.replace(mention, "")
                self.repo.update_post(post_id, {"tweet": text.lstrip().rstrip()})
        return {"status": 200, "post_id": post_id}

    # ------------------------------------------------------------------- comment

    def _deduped(self, existing: Dict[str, Any]) -> Dict[str, Any]:
        return {"status": 200, "comment_id": existing["id"], "deduped": True}

    def create_comment(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/comment``: ``{"status": 200, "comment_id": id, "deduped": bool}``.

        Unknown user or parent is ``InvalidRequest(400)``, a scaffold text ``InvalidRequest(422)``. A comment whose
        text is a single word that was a mention of an unknown user is removed again and its id is still returned
        (reference behavior).
        """
        account_id = require_key(data, "user_id")
        post_id = require_key(data, "post_id")
        text = str(data.get("text", "")).strip().strip('"')
        emotions = data.get("emotions") or []
        hashtags = data.get("hashtags") or []
        mentions = data.get("mentions") or []
        tid = require_id(require_key(data, "tid"), "tid")
        client_action_id = str(data.get("client_action_id") or "").strip()[:96] or None

        user = self._user(account_id)
        post = self.repo.get_post(post_id) if is_id(post_id) else None

        text = sanitize_generated_text(text.strip("-"), max_len=MAX_TEXT)
        if not text:
            raise InvalidRequest("prompt scaffold", 422, prompt_scaffold_body("text"))
        dedupe_key = comment_dedupe_key(text)
        if user is None or post is None:
            raise InvalidRequest(
                "invalid comment payload",
                400,
                {"status": 400, "error": "invalid comment payload"},
            )

        if client_action_id:
            existing = self.repo.find_comment_by_action(user["id"], client_action_id)
            if existing is not None:
                self._log_dedupe("client_action_id", user, post_id, tid, existing)
                return self._deduped(existing)
        if dedupe_key:
            existing = self.repo.find_comment_by_dedupe(user["id"], post_id, tid, dedupe_key)
            if existing is not None:
                self._log_dedupe("same_parent_round_text", user, post_id, tid, existing)
                return self._deduped(existing)

        root_id = resolve_thread_root_id(self.repo, post)
        comment_id = new_id_for("post")
        created = self.repo.create_post(
            dict(
                id=comment_id,
                tweet=text,
                round=tid,
                user_id=user["id"],
                comment_to=post_id,
                thread_id=root_id,
                dedupe_key=dedupe_key,
                client_action_id=client_action_id,
            )
        )
        if created is None:  # a concurrent writer inserted the same action or text first
            existing = None
            if client_action_id:
                existing = self.repo.find_comment_by_action(user["id"], client_action_id)
            if existing is None and dedupe_key:
                existing = self.repo.find_comment_by_dedupe(user["id"], post_id, tid, dedupe_key)
            if existing is not None:
                self._log_dedupe("integrity_conflict", user, post_id, tid, existing)
                return self._deduped(existing)
            raise InvalidRequest(
                "comment create conflict", 500, {"status": 500, "error": "comment create conflict"}
            )

        parent_sentiment = ""
        rows = self.repo.get_sentiment_rows(post_id)
        if rows:
            compound = rows[0]["compound"]
            parent_sentiment = "pos" if compound > 0.05 else "neg" if compound < -0.05 else "neu"
        self._annotate_toxicity(comment_id, text)
        sentiment = self._sentiment(text)
        for topic_id in self.repo.get_post_topic_ids(root_id) if root_id else []:
            self.repo.add_post_topic(comment_id, topic_id)
            if sentiment is not None:
                self._sentiment_row(
                    comment_id,
                    user["id"],
                    tid,
                    topic_id,
                    sentiment,
                    sentiment_parent=parent_sentiment,
                    is_comment=1,
                )
        self._annotate_emotions(comment_id, emotions)
        for tag in hashtags:
            tag = normalize_hashtag(tag)
            if len(tag) < 1:
                continue
            self.repo.link_hashtag(comment_id, tag)
        for mention in mentions:
            if len(mention) < 1:
                continue
            target = self.users.find_user(username=mention.strip("@"))
            if target is not None:
                self.repo.add_mention(target["id"], comment_id, tid)
            else:
                text = text.replace(mention, "")
                stripped = text.lstrip().rstrip()
                if len(stripped.split(" ")) > 1:
                    self.repo.update_post(comment_id, {"tweet": stripped})
                else:
                    self.repo.delete_post(comment_id)
        return {"status": 200, "comment_id": comment_id, "deduped": False}

    def _log_dedupe(self, reason, user, parent_id, tid, existing) -> None:
        self.logger.info(
            "comment_deduped",
            extra={
                "reason": reason,
                "user_id": user["id"],
                "parent_id": parent_id,
                "round": tid,
                "comment_id": existing["id"],
            },
        )
