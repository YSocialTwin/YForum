"""Reaction service: likes, dislikes and the other reactions to a post or comment (``/reaction``).

Differences from the reference are intentional and listed in ``tests/parity/deviations.md``:

* Q-5: the reference reads *every* sentiment row of the post, including the rows that earlier reactions wrote, and
  writes one more for each, so the rows double with every reaction. Here the reaction sentiment is derived only from the
  sentiment of the text of the post (rows with ``is_reaction = 0``), one row per topic per reaction.
* the reference keeps a reaction row for a post id that is not a number (``"abc"``) before it fails with 500; here
  the id is validated first and nothing is written.

A reaction to a post that does not exist is stored (the reference does too; the foreign key is not enforced on SQLite)
and answers 200; on PostgreSQL the foreign key refuses the row, which is ignored, as in the reference.
"""

from typing import Any, Dict

from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest


class ReactionService:
    def __init__(self, services):
        self.repo = services.post_repo
        self.users = services.user_repo
        self.logger = services.logger

    def add_reaction(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/reaction``: ``{"status": 200, "reaction_id": id or None}``."""
        account_id = require_key(data, "user_id")
        post_id = require_key(data, "post_id")
        reaction_type = require_key(data, "type")
        tid = require_id(require_key(data, "tid"), "tid")
        user = self.users.get_user(account_id) if is_id(account_id) else None
        if user is None:
            raise InvalidRequest("user not found", 500)
        post_id = require_id(post_id, "post_id")

        reaction_id = self.repo.add_reaction(
            dict(post_id=post_id, user_id=user["id"], round=tid, type=reaction_type)
        )
        for row in self.repo.get_sentiment_rows(post_id):
            compound = row["compound"]
            parent = "pos" if compound > 0.05 else "neg" if compound < -0.05 else "neu"
            self.repo.add_post_sentiment(
                dict(
                    post_id=post_id,
                    user_id=user["id"],
                    pos=0 if reaction_type == "dislike" else 1,
                    neg=0 if reaction_type == "like" else 1,
                    neu=0,
                    compound=1 if reaction_type == "like" else -1,
                    sentiment_parent=parent,
                    round=tid,
                    is_reaction=1,
                    topic_id=row["topic_id"],
                )
            )
        self.repo.increment_reaction_count(post_id)
        return {"status": 200, "reaction_id": reaction_id}
