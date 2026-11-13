"""Interests, topics, votes and churn: the routes the rule-based agents need, brought forward from F7/F8 to F5 (Q-29).

``/set_interests``, ``/set_user_interests``, ``/get_user_interests``, ``/get_post_topics``, ``/get_post_topics_name``,
``/get_topics``, ``/churn`` and ``/cast_preference`` of YServerReddit, with the identifiers of D-1. The time window of
``/get_user_interests`` is measured in round numbers (``rounds.seq``, Q-20). The F8 opinion, stress and custom feature
routes are not here.
"""

from typing import Any, Dict, List

from YForum.ids import new_id_for
from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.post_service import resolve_thread_root_id


class InterestService:
    def __init__(self, services):
        self.repo = services.interest_repo
        self.posts = services.post_repo
        self.users = services.user_repo

    def set_interests(self, data: List[str]) -> Dict[str, Any]:
        """``/set_interests``: one row per name given, duplicates included (the reference has no uniqueness on the name)."""
        if data is None or isinstance(data, (int, float, bool)):
            raise InvalidRequest("a list of names is expected", 500)
        for name in data:
            self.repo.add_interest(str(name))
        return {"status": 200}

    def get_topics(self, data=None) -> List[Dict[str, Any]]:
        return self.repo.list_interests()

    def _interest_id(self, interest: Any) -> str:
        if isinstance(interest, str) and not is_id(interest):
            return self.repo.ensure_interest(interest)
        if not is_id(interest) or not self.repo.interest_exists(interest):
            raise InvalidRequest("unknown interest", 500)
        return interest

    def set_user_interests(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/set_user_interests``: one row per interest (name or id) for the user in the round."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        interests = require_key(data, "interests")
        round_id = require_id(require_key(data, "round"), "round")
        if not self.repo.user_exists(user_id):
            raise InvalidRequest("user not found", 500)
        ids = [self._interest_id(item) for item in interests]
        self.repo.add_user_interests(user_id, ids, round_id)
        return {"status": 200}

    def get_user_interests(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """``/get_user_interests``: topics of the user in the attention window with their counts, most frequent first."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        round_id = require_id(require_key(data, "round_id"), "round_id")
        window = int(require_key(data, "time_window"))
        high = self.repo.round_seq(round_id)
        if high is None:
            raise InvalidRequest("unknown round", 500)
        return self.repo.user_interest_counts(user_id, max(0, high - window), high)

    def get_sentiment(self, data: Dict[str, Any]) -> List[Dict[str, str]]:
        """``/get_sentiment``: the latest sentiment of the user on each named interest, thresholded at +-0.05."""
        user_id = require_key(data, "user_id")
        interests = require_key(data, "interests")
        result = []
        for interest in interests:
            topic_id = self.repo.find_interest_id(interest)
            if topic_id is None:
                continue
            row = self.posts.latest_sentiment(user_id, topic_id) if is_id(user_id) else None
            if row is None:
                continue
            compound = row["compound"]
            if compound > 0.05:
                sentiment = "positive"
            elif compound < -0.05:
                sentiment = "negative"
            else:
                sentiment = "neutral"
            result.append({"topic": interest, "sentiment": sentiment})
        return result

    def topics_of_post(self, post_id: str) -> List[str]:
        """Topic ids of a post: its own, else those of the root of its thread (as ``/get_post_topics``)."""
        post = self.posts.get_post(post_id) if is_id(post_id) else None
        if post is None:
            return []
        own = self.repo.post_topics(post_id)
        if own:
            return own
        root = resolve_thread_root_id(self.posts, post)
        return self.repo.post_topics(root) if root else []

    def get_post_topics(self, data: Dict[str, Any]) -> List[str]:
        return self.topics_of_post(require_key(data, "post_id"))

    def get_post_topics_name(self, data: Dict[str, Any]) -> List[str]:
        return self.repo.interest_names(self.topics_of_post(require_key(data, "post_id")))

    def record_post_interests(self, user_id: str, post_id: str, round_id: str) -> int:
        """The user's interests after an interaction with a post: one row per topic of the post (client ``__update_user_interests``)."""
        topics = self.topics_of_post(post_id)
        return self.repo.add_user_interests(user_id, topics, round_id) if topics else 0

    def cast_preference(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/cast_preference``: a vote (``R``, ``D`` or ``U``) of a user on a post."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        content_id = require_id(require_key(data, "content_id"), "content_id")
        tid = require_id(require_key(data, "tid"), "tid")
        if not (self.repo.user_exists(user_id) and self.repo.post_exists(content_id)):
            raise InvalidRequest("user or content not found", 500)
        self.repo.add_vote(
            dict(
                round=tid,
                user_id=user_id,
                preference=require_key(data, "vote"),
                content_type=require_key(data, "content_type"),
                content_id=content_id,
            )
        )
        return {"status": 200}

    def churn_agents(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/churn``: one user leaves (``user_id``) or the ``n_users`` that posted longest ago do (``removed`` is ``{id: None}``)."""
        left_on = require_id(require_key(data, "left_on"), "left_on")
        if "user_id" in data:
            if not self.repo.mark_left(str(data["user_id"]), left_on):
                return {"status": 404, "removed": {}}
            return {"status": 200, "removed": {str(data["user_id"]): None}}
        removed = {}
        for user_id in self.repo.least_recently_active(int(require_key(data, "n_users"))):
            self.repo.mark_left(user_id, left_on)
            removed[user_id] = None
        return {"status": 200, "removed": removed}

    # ------------------------------------------------------------- communities

    TOPIC_NAME_MAX = 20
    TOPIC_NAME_MIN = 3

    @classmethod
    def _topic_name(cls, raw: Any) -> str:
        name = " ".join(str(raw or "").replace("\n", " ").split()).lstrip("#").strip()
        return name[: cls.TOPIC_NAME_MAX].strip()

    def create_topic(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/create_topic``: a thematic community founded by an agent (opt-in feature, same contract as YServerReddit).

        An existing name (case-insensitive) is returned with ``created: false``; the founder gets the topic among
        its interests. 400 for an unusable name, 404 for an unknown user, 409 when ``max_topics`` is reached.
        """
        user_id = require_id(require_key(data, "user_id"), "user_id")
        tid = require_id(require_key(data, "tid"), "tid")
        name = self._topic_name(require_key(data, "name"))
        if len(name) < self.TOPIC_NAME_MIN:
            raise InvalidRequest("invalid topic name", 400)
        if not self.repo.user_exists(user_id):
            raise InvalidRequest("user not found", 404)
        existing = None
        for row in self.repo.list_interests():
            if row["name"].lower() == name.lower():
                existing = row
                break
        created = existing is None
        if created:
            limit = int(data.get("max_topics") or 0)
            if limit and len(self.repo.list_interests()) >= limit:
                raise InvalidRequest("topic limit reached", 409)
            given = data.get("topic_id")
            topic_id = self.repo.add_interest(name, given if is_id(given) else None)
            topic_name = name
        else:
            topic_id, topic_name = existing["id"], existing["name"]
        self.repo.add_user_interests(user_id, [topic_id], tid)
        return {"status": 200, "id": topic_id, "name": topic_name, "created": created}

    def crosspost_thread(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/crosspost_thread``: the thread of ``post_id`` is shown in another community as a share (``shared_from``)."""
        user_id = require_id(require_key(data, "user_id"), "user_id")
        tid = require_id(require_key(data, "tid"), "tid")
        post_id = data.get("post_id")
        if (
            not post_id
        ):  # a batched client does not know the id yet: the last original post of the user in the round
            post_id = self.posts.latest_root_post(user_id, tid)
            if post_id is None:
                raise InvalidRequest("post not found", 404)
        post_id = require_id(post_id, "post_id")
        topic_id = require_id(require_key(data, "topic_id"), "topic_id")
        text = str(data.get("text") or "").strip('"').strip()
        if not self.repo.user_exists(user_id):
            raise InvalidRequest("user not found", 404)
        original = self.posts.get_post(post_id)
        if original is None:
            raise InvalidRequest("post not found", 404)
        if not self.repo.interest_exists(topic_id):
            raise InvalidRequest("topic not found", 404)
        if original.get("comment_to") not in (None, "", NO_VALUE):
            raise InvalidRequest("only thread roots can be cross-posted", 400)
        if original.get("shared_from") not in (None, "", NO_VALUE):
            original = self.posts.get_post(original["shared_from"]) or original
        if topic_id in self.posts.get_post_topic_ids(original["id"]):
            raise InvalidRequest("already in that topic", 409)
        existing = self.posts.find_crosspost(original["id"], topic_id)
        if existing is not None:
            return {"status": 200, "id": existing, "deduped": True}
        new_id = new_id_for("post")
        self.posts.create_post(
            dict(
                id=new_id,
                tweet=text or original["tweet"],
                round=tid,
                user_id=user_id,
                comment_to=NO_VALUE,
                thread_id=new_id,
                shared_from=original["id"],
            )
        )
        self.posts.add_post_topic(new_id, topic_id)
        self.repo.add_user_interests(user_id, [topic_id], tid)
        return {"status": 200, "id": new_id, "deduped": False}
