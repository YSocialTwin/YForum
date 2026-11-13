"""Small value types shared by the recommenders and the SQL repository."""

from dataclasses import dataclass
from typing import List, Optional

NO_LIMIT = None


def sql_limit(value: int) -> Optional[int]:
    """The ``LIMIT`` the reference's SQLite database applies: a negative limit means no limit (``None`` here)."""
    return None if value < 0 else value


@dataclass(frozen=True)
class PostFilter:
    """Which posts a query may return, in the vocabulary of the reference's ``/read`` queries.

    ``visibility``  rounds with ``rounds.seq`` below it are out (``Post.round >= visibility`` of the reference);
    ``uid``         when set, the posts of this user are out (``Post.user_id != uid``);
    ``news_only``   only posts that carry an article (``Post.news_id IS NOT NULL``);
    ``pages``       when set (a list, possibly empty), only posts of these accounts (``Post.user_id IN pages``);
    ``top_level``   only threads, not comments (``Post.comment_to == -1``).
    """

    visibility: int
    uid: Optional[str] = None
    news_only: bool = False
    pages: Optional[List[str]] = None
    top_level: bool = False
