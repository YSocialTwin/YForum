"""Abstract repository interfaces of the forum (same layering as YSimulator ``repositories/base_repository.py``).

A repository owns the persistence of one family of entities and returns plain dicts with string identifiers (D-1),
so a service never touches a session. The SQL implementations (``sql_*``) serve SQLite and PostgreSQL through
SQLAlchemy; Redis is not used by the forum (the data of the reference lives in SQL, see ``database_adapter``).
Insertion order is always ``seq`` (Q-2), never the identifier.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseRepository(ABC):
    """Common operations."""

    @abstractmethod
    def health_check(self) -> bool:
        """True when the database answers."""


class UserRepository(BaseRepository):
    """Users (``user_mgmt``)."""

    @abstractmethod
    def add_user(self, values: Dict[str, Any]) -> Optional[str]:
        """Insert a user; the id of the new row, or None when a unique constraint refuses it."""

    @abstractmethod
    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """The user with this id."""

    @abstractmethod
    def find_user(
        self, username: Optional[str] = None, email: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """The first user (by ``seq``) with the given username and/or email (an argument left None is not tested)."""

    @abstractmethod
    def update_user(self, user_id: str, values: Dict[str, Any]) -> bool:
        """Set columns of a user."""

    @abstractmethod
    def get_post_author(self, post_id: str) -> Optional[Dict[str, Any]]:
        """The user that wrote a post, None when the post or the user does not exist."""

    @abstractmethod
    def post_exists(self, post_id: str) -> bool:
        """True when a post or comment with this id exists."""

    @abstractmethod
    def get_timeline(self, user_id: str) -> List[Dict[str, Any]]:
        """Posts of a user, newest first (by ``seq``), each with its counts of reposts, likes, dislikes, comments."""


class PostRepository(BaseRepository):
    """Posts, comments, their annotations and the reactions to them."""

    @abstractmethod
    def get_post(self, post_id: str) -> Optional[Dict[str, Any]]:
        """The post or comment with this id."""

    @abstractmethod
    def create_post(self, values: Dict[str, Any]) -> Optional[str]:
        """Insert a post; the id, or None when a unique constraint refuses it (comment dedupe)."""

    @abstractmethod
    def update_post(self, post_id: str, values: Dict[str, Any]) -> bool:
        """Set columns of a post."""

    @abstractmethod
    def delete_post(self, post_id: str) -> bool:
        """Delete a post (a comment that is left empty after its mentions are stripped)."""

    @abstractmethod
    def find_comment_by_action(
        self, user_id: str, client_action_id: str
    ) -> Optional[Dict[str, Any]]:
        """The post a user created with this idempotency token."""

    @abstractmethod
    def find_comment_by_dedupe(
        self, user_id: str, parent_id: str, round_id: str, dedupe_key: str
    ) -> Optional[Dict[str, Any]]:
        """The comment of a user on a parent in a round with this dedupe key."""

    @abstractmethod
    def add_post_topic(self, post_id: str, topic_id: str) -> str:
        """Link a post to a topic (community); the id of the link."""

    @abstractmethod
    def get_post_topic_ids(self, post_id: str) -> List[str]:
        """Topic ids linked to a post, in insertion order."""

    @abstractmethod
    def get_topic_names(self, topic_ids: List[str]) -> Dict[str, str]:
        """Names of the topics (``interests``) that exist."""

    @abstractmethod
    def add_post_emotion(self, post_id: str, emotion: str) -> bool:
        """Link a post to a known emotion by name; False when the emotion does not exist."""

    @abstractmethod
    def link_hashtag(self, post_id: str, hashtag: str) -> str:
        """Link a post to a hashtag, creating the hashtag (case-insensitive) when new; the id of the hashtag."""

    @abstractmethod
    def add_mention(self, user_id: str, post_id: str, round_id: str) -> str:
        """Record that a post mentions a user."""

    @abstractmethod
    def get_sentiment_rows(self, post_id: str) -> List[Dict[str, Any]]:
        """Sentiment rows of the text of a post (``is_reaction = 0``, Q-5), in insertion order."""

    @abstractmethod
    def add_post_sentiment(self, values: Dict[str, Any]) -> str:
        """Insert a sentiment row."""

    @abstractmethod
    def latest_sentiment(self, user_id: str, topic_id: str) -> Optional[Dict[str, Any]]:
        """The last sentiment row of a user on a topic (any kind), by insertion order."""

    @abstractmethod
    def add_post_toxicity(self, values: Dict[str, Any]) -> str:
        """Insert a toxicity row (``post_id`` and the eight scores)."""

    @abstractmethod
    def get_thread_posts(
        self, thread_root_id: str, limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Posts whose ``thread_id`` is the root, oldest first, each with ``username`` and the image description."""

    @abstractmethod
    def add_reaction(self, values: Dict[str, Any]) -> Optional[str]:
        """Insert a reaction; the id, or None when the database refuses it."""

    @abstractmethod
    def increment_reaction_count(self, post_id: str) -> bool:
        """Add one to ``post.reaction_count`` (atomically); False when the post does not exist."""


class FollowRepository(BaseRepository):
    """Follow edges (stored as the reference stores them: ``follow.user_id`` follows ``follow.follower_id``)."""

    @abstractmethod
    def latest_edge(self, user_id: str, follower_id: str) -> Optional[Dict[str, Any]]:
        """The most recent row (by ``seq``) for exactly this ordered pair."""

    @abstractmethod
    def add_edge(self, values: Dict[str, Any]) -> str:
        """Insert a follow or unfollow row."""

    @abstractmethod
    def list_edges(self, user_id: str) -> List[Dict[str, Any]]:
        """Every row whose ``user_id`` is this user, oldest first."""


class ReportRepository(BaseRepository):
    """Moderation reports (``reported``)."""

    @abstractmethod
    def add_report(self, values: Dict[str, Any]) -> str:
        """Insert a report; the id of the row."""


class SystemMessageRepository(BaseRepository):
    """System messages addressed to users, and the rounds they refer to."""

    @abstractmethod
    def get_system_messages(self, to_uid: str) -> List[Dict[str, Any]]:
        """System messages addressed to a user, oldest first, each with ``from_round_seq`` (None when not placeable)."""

    @abstractmethod
    def latest_round_seq(self) -> Optional[int]:
        """``seq`` of the most recent round, None when there is none."""

    @abstractmethod
    def resolve_round_seq(self, round_id: Optional[str]) -> Optional[int]:
        """Number of a round for arithmetic (``rounds.seq``), None when it cannot be placed."""


class RecsysRepository(BaseRepository):
    """Queries of the content and follow recommenders (``/read``, ``/search``, ``/read_mentions``, ``/follow_suggestions``).

    Every ordering the reference leaves to the autoincrement id is ``seq`` here, with the same direction (Q-2), and the
    rule for ties is the one of ``tests/parity/recsys-tiebreak.md``. A ``limit`` below zero means "no limit", as it does
    in the SQLite database of the reference.
    """

    @abstractmethod
    def current_round(self) -> Optional[Dict[str, Any]]:
        """The most recent round (``id``, ``seq``), None when there is none."""

    @abstractmethod
    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """``id``, ``seq`` and ``leaning`` of a user, None when it does not exist."""

    @abstractmethod
    def page_ids(self, leaning: Optional[str]) -> List[str]:
        """Ids of the news pages (``is_page = 1``) with this political leaning, oldest first."""

    @abstractmethod
    def followed_ids(self, user_id: Optional[str]) -> List[str]:
        """Accounts the user follows: the ``follower_id`` values with an odd number of rows for the pair (``get_follows``)."""

    @abstractmethod
    def posts_ordered(
        self,
        flt,
        order: str,
        limit: int,
        scope: Optional[str] = None,
        viewer: Optional[str] = None,
        exclude_ids=(),
    ) -> List[Dict[str, Any]]:
        """Posts passing ``flt``, ``order`` ``"recent"`` (newest first) or ``"popular"`` (most reactions, then newest).

        ``scope`` ``"followed"`` / ``"others"`` keeps the posts of the accounts ``viewer`` follows / does not follow.
        Rows carry ``id``, ``seq``, ``user_id``, ``round_seq``, ``reaction_count``, ``thread_id``.
        """

    @abstractmethod
    def random_post_ids(self, flt, limit: int, rng) -> List[str]:
        """``limit`` distinct posts passing ``flt`` drawn at random with ``rng`` (``ORDER BY random() LIMIT``)."""

    @abstractmethod
    def add_recommendation(self, user_id: str, post_ids: List[str], round_id: str) -> str:
        """Record what was recommended to a user (``recommendations``); the id of the row."""

    @abstractmethod
    def vote_counts(self, post_ids: List[str]) -> Dict[str, Any]:
        """``{post_id: (likes, dislikes)}`` for the posts that have at least one like or dislike."""

    @abstractmethod
    def comment_counts(self, thread_ids: List[str]) -> Dict[str, int]:
        """``{thread_id: number of comments}`` over all rounds (a thread without comments is absent)."""

    @abstractmethod
    def common_interest_posts(
        self, flt, user_id: Optional[str], scope: str, limit: int
    ) -> List[str]:
        """Posts whose topics match the user's interests, most matching topics first, ties newest first.

        ``scope`` ``"followed"`` keeps the accounts the user follows, ``"others"`` the rest.
        """

    @abstractmethod
    def posts_by_reactions(self, flt, users, types, limit: int) -> List[str]:
        """Posts the ``users`` reacted to with one of ``types``, most reacting users first, ties newest first.

        ``users`` is ``("ids", [user ids])`` or ``("common", user_id, scope)``: the users who share an interest with
        ``user_id`` and (``scope`` ``"followed"``) are followed by it or (``"others"``) are not.
        """

    @abstractmethod
    def fallback_posts(self, flt, limit: int) -> List[str]:
        """The oldest posts passing ``flt`` (what the reference returns when a reaction query finds nothing)."""

    @abstractmethod
    def similar_user_ids(self, user_id: str, limit: int) -> List[str]:
        """The users the reference calls "similar" to ``user_id`` (see ``tests/parity/recsys-tiebreak.md``)."""

    @abstractmethod
    def posts_by_authors(self, flt, user_ids: List[str], limit: int) -> List[str]:
        """Posts of these users passing ``flt``, newest first."""

    @abstractmethod
    def recent_hashtag_ids(self, user_id: str, visibility: int, limit: int) -> List[str]:
        """Hashtags of the user's posts in the window, the ``limit`` first in the order the hashtags were first used."""

    @abstractmethod
    def hashtag_post_rows(self, hashtag_ids: List[str], user_id: str, visibility: int) -> List[str]:
        """One post id per (post, hashtag) row on those hashtags, from posts of other users in the window."""

    @abstractmethod
    def open_mentions(self, user_id: str, visibility: int) -> List[Dict[str, Any]]:
        """Unanswered mentions of the user in the window (``id``, ``post_id``)."""

    @abstractmethod
    def mark_mention_answered(self, mention_id: str) -> None:
        """Set ``answered`` on a mention."""

    @abstractmethod
    def user_ids_in_order(self) -> List[str]:
        """Every user id, oldest first (the population the reference's ``ORDER BY random()`` draws from)."""

    @abstractmethod
    def user_leanings(self, user_ids: List[str]) -> Dict[str, Optional[str]]:
        """``leaning`` of each of these users that exists (an id missing from the answer is not a user)."""

    @abstractmethod
    def top_followed(self, limit: int) -> List[Any]:
        """``(account, number of follow rows)`` for the accounts with most ``follow`` rows, most first, ties newest first."""

    @abstractmethod
    def follow_edges(self, user_ids: List[str]) -> List[Any]:
        """``(user_id, follower_id)`` of every ``follow`` row (action ``follow``) whose ``user_id`` is in ``user_ids``, oldest first."""

    @abstractmethod
    def follow_row_counts(self, user_ids: List[str]) -> Dict[str, int]:
        """Number of ``follow`` rows (any action) with each of these ``user_id``."""
