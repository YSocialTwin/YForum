"""Thread service: thread root, thread listing and tree, post lookup, community of a post.

Routes ``/post_thread``, ``/get_thread_tree``, ``/get_thread_root`` and ``/get_post`` of YServerReddit. The order of
the posts of a thread is insertion order (``seq``), where the reference orders by the integer id.
"""

from typing import Any, Dict, List, Optional

from YForum.YServer.classes.models import NO_VALUE
from YForum.YServer.services.common import is_id, require_key
from YForum.YServer.services.errors import InvalidRequest
from YForum.YServer.services.post_service import resolve_thread_root_id


class ThreadService:
    def __init__(self, services):
        self.repo = services.post_repo

    def get_thread_root(self, data: Dict[str, Any]):
        """``/get_thread_root``: the id of the root, ``{"status": 404}`` for an unknown post."""
        post_id = require_key(data, "post_id")
        post = self.repo.get_post(post_id) if is_id(post_id) else None
        if post is None:
            return {"status": 404}
        return resolve_thread_root_id(self.repo, post)

    def get_post(self, data: Dict[str, Any]) -> str:
        """``/get_post``: the text of a post; an unknown post is ``InvalidRequest(500)``."""
        post_id = require_key(data, "post_id")
        post = self.repo.get_post(post_id) if is_id(post_id) else None
        if post is None:
            raise InvalidRequest("post not found", 500)
        return post["tweet"]

    @staticmethod
    def _text(row: Dict[str, Any]) -> str:
        description = row.get("image_description")
        return f"[Image: {description}] {row['tweet']}" if description else row["tweet"]

    def post_thread(self, data: Optional[Dict[str, Any]]):
        """``/post_thread``: ``"@user - text\\n"`` for every post of the thread, or an error body (HTTP 200)."""
        post_id = (data or {}).get("post_id")
        if not is_id(post_id):
            return {"status": 400, "error": "Invalid post_id"}
        post = self.repo.get_post(post_id)
        if post is None:
            return {"status": 404, "error": "Post not found"}
        root_id = resolve_thread_root_id(self.repo, post)
        if root_id is None:
            return []
        return [
            f"@{row['username']} - {self._text(row)}\n"
            for row in self.repo.get_thread_posts(root_id)
        ]

    def get_thread_tree(self, data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """``/get_thread_tree``: ``{"status": 200, "thread_root_id", "posts": [...]}`` in insertion order."""
        data = data or {}
        post_id = data.get("post_id")
        if not is_id(post_id):
            raise InvalidRequest(
                "Invalid post_id", 400, {"status": 400, "error": "Invalid post_id"}
            )
        limit = data.get("limit", 200)
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 200
        limit = 200 if limit <= 0 else min(limit, 2000)
        post = self.repo.get_post(post_id)
        if post is None:
            raise InvalidRequest("Post not found", 404, {"status": 404, "error": "Post not found"})
        root_id = resolve_thread_root_id(self.repo, post) or post["id"]
        posts: List[Dict[str, Any]] = []
        for row in self.repo.get_thread_posts(root_id, limit):
            comment_to = row.get("comment_to")
            posts.append(
                {
                    "post_id": row["id"],
                    "comment_to": None if comment_to in (NO_VALUE, None) else comment_to,
                    "user_id": row["user_id"],
                    "username": row["username"],
                    "text": self._text(row),
                    "round": row["round"],
                    "reaction_count": int(row.get("reaction_count") or 0),
                }
            )
        return {"status": 200, "thread_root_id": root_id, "posts": posts}

    def get_post_community(self, post_id: str) -> Dict[str, Any]:
        """Community (topic, ``subreddit``) of a post: its own topics, else those of its thread root.

        Same rule as ``/get_post_topics`` of the reference (F7 serves the route); returns ``{"topic_ids", "names"}``.
        """
        post = self.repo.get_post(post_id) if is_id(post_id) else None
        topic_ids = self.repo.get_post_topic_ids(post_id) if post is not None else []
        if post is not None and not topic_ids:
            root_id = resolve_thread_root_id(self.repo, post)
            topic_ids = self.repo.get_post_topic_ids(root_id) if root_id else []
        return {"topic_ids": topic_ids, "names": self.repo.get_topic_names(topic_ids)}
